package com.autodiag.backend.service;

import com.autodiag.backend.dto.DiagnosisSummary;
import com.autodiag.backend.dto.RepairRequest;
import com.autodiag.backend.dto.RepairView;
import com.autodiag.backend.dto.TrainingCase;
import com.autodiag.backend.dto.TrainingStats;
import com.autodiag.backend.exception.BadRequestException;
import com.autodiag.backend.model.DiagnosisRecord;
import com.autodiag.backend.model.RepairRecord;
import com.autodiag.backend.model.Vehicle;
import com.autodiag.backend.repository.DiagnosisRecordRepository;
import com.autodiag.backend.repository.RepairRecordRepository;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/**
 * Repair feedback: what was actually wrong with the car. Each confirmed repair, paired with the data the
 * AI saw before it, is a real training example (GET /api/v1/training/cases).
 */
@Service
public class RepairService {

    public static final String OTHER = "other";
    /** A repair is linked to the latest diagnosis made up to this many days before it. */
    static final int AUTO_LINK_DAYS = 30;

    private final VehicleService vehicleService;
    private final DiagnosisService diagnosisService;
    private final DiagnosisRecordRepository diagnoses;
    private final RepairRecordRepository repairs;

    public RepairService(VehicleService vehicleService, DiagnosisService diagnosisService,
                         DiagnosisRecordRepository diagnoses, RepairRecordRepository repairs) {
        this.vehicleService = vehicleService;
        this.diagnosisService = diagnosisService;
        this.diagnoses = diagnoses;
        this.repairs = repairs;
    }

    @Transactional
    public RepairView record(String vehicleId, RepairRequest req) {
        Vehicle vehicle = vehicleService.find(vehicleId);
        String cause = req.confirmedCause().trim();
        if (OTHER.equals(cause) && (req.otherDescription() == null || req.otherDescription().isBlank())) {
            throw new BadRequestException("Describe the fault when the cause is \"other\".");
        }

        LocalDateTime endOfRepairDay = req.repairDate().plusDays(1).atStartOfDay();
        DiagnosisRecord diagnosis;
        if (req.diagnosisId() != null) {
            diagnosis = diagnoses.findById(req.diagnosisId())
                    .filter(d -> d.getVehicle().getVehicleId().equals(vehicleId))
                    .orElseThrow(() -> new BadRequestException(
                            "Diagnosis " + req.diagnosisId() + " does not belong to " + vehicleId));
            if (diagnosis.getCreatedAt().isAfter(endOfRepairDay)) {
                throw new BadRequestException("That diagnosis was made after the repair date.");
            }
        } else {
            diagnosis = diagnoses.findFirstByVehicleAndCreatedAtBetweenOrderByCreatedAtDesc(
                    vehicle, req.repairDate().minusDays(AUTO_LINK_DAYS).atStartOfDay(), endOfRepairDay).orElse(null);
        }

        RepairRecord r = new RepairRecord();
        r.setVehicle(vehicle);
        r.setDiagnosis(diagnosis);
        r.setRepairDate(req.repairDate());
        r.setConfirmedCause(cause);
        r.setConfirmedTitle(blankToNull(req.confirmedTitle()));
        r.setOtherDescription(blankToNull(req.otherDescription()));
        r.setWorkDone(req.workDone().trim());
        r.setOutcome(req.outcome());
        r.setNotes(blankToNull(req.notes()));
        if (diagnosis == null) {
            // No diagnosis to learn from: snapshot the data from before the repair day instead
            // (the whole day when it is today, since the repair was most likely just done).
            LocalDateTime until = req.repairDate().isBefore(LocalDate.now())
                    ? req.repairDate().atStartOfDay() : LocalDateTime.now();
            r.setSnapshotJson(diagnosisService.snapshotJson(vehicle, until));
        }
        return toView(repairs.save(r));
    }

    @Transactional(readOnly = true)
    public List<RepairView> list(String vehicleId) {
        return repairs.findByVehicleOrderByRepairDateDescIdDesc(vehicleService.find(vehicleId))
                .stream().map(RepairService::toView).toList();
    }

    @Transactional(readOnly = true)
    public List<DiagnosisSummary> recentDiagnoses(String vehicleId, int limit) {
        return diagnoses.findByVehicleOrderByCreatedAtDesc(vehicleService.find(vehicleId),
                        PageRequest.of(0, Math.max(1, Math.min(limit, 50))))
                .stream()
                .map(d -> new DiagnosisSummary(d.getId(), d.getCreatedAt(), d.getSeverity(), d.getPredictedCause(),
                        d.getPredictedTitle(), d.getConfidence(), d.getModelVersion()))
                .toList();
    }

    /** Repairs with a known cause and model input. Only FIXED ones unless {@code includeUnfixed}. */
    @Transactional(readOnly = true)
    public List<TrainingCase> trainingCases(boolean includeUnfixed) {
        return repairs.findAllByOrderByIdAsc().stream()
                .filter(r -> includeUnfixed || "FIXED".equals(r.getOutcome()))
                .filter(r -> !OTHER.equals(r.getConfirmedCause()))
                .filter(r -> payload(r) != null)
                .map(r -> new TrainingCase(r.getId(), r.getVehicle().getVehicleId(), r.getRepairDate(),
                        r.getConfirmedCause(), r.getOutcome(),
                        r.getDiagnosis() == null ? null : r.getDiagnosis().getId(),
                        r.getDiagnosis() == null ? null : r.getDiagnosis().getPredictedCause(),
                        r.getDiagnosis() == null ? null : r.getDiagnosis().getModelVersion(),
                        payload(r)))
                .toList();
    }

    @Transactional(readOnly = true)
    public TrainingStats stats() {
        List<RepairRecord> all = repairs.findAllByOrderByIdAsc();
        long fixed = 0, usable = 0, judged = 0, agreed = 0;
        Map<String, Long> byCause = new TreeMap<>();
        for (RepairRecord r : all) {
            if (!"FIXED".equals(r.getOutcome())) continue;
            fixed++;
            byCause.merge(r.getConfirmedCause(), 1L, Long::sum);
            if (!OTHER.equals(r.getConfirmedCause()) && payload(r) != null) usable++;
            Boolean ok = agreed(r);
            if (ok != null) {
                judged++;
                if (ok) agreed++;
            }
        }
        return new TrainingStats(all.size(), fixed, usable, judged, agreed,
                judged == 0 ? null : (double) agreed / judged, byCause);
    }

    private static String payload(RepairRecord r) {
        return r.getDiagnosis() != null ? r.getDiagnosis().getPayloadJson() : r.getSnapshotJson();
    }

    /** Did the linked diagnosis name the confirmed cause? Null when it can't be judged. */
    static Boolean agreed(RepairRecord r) {
        DiagnosisRecord d = r.getDiagnosis();
        if (d == null || d.getPredictedCause() == null || OTHER.equals(r.getConfirmedCause())) return null;
        return d.getPredictedCause().equals(r.getConfirmedCause());
    }

    static RepairView toView(RepairRecord r) {
        DiagnosisRecord d = r.getDiagnosis();
        return new RepairView(r.getId(), r.getVehicle().getVehicleId(), r.getRepairDate(), r.getConfirmedCause(),
                r.getConfirmedTitle(), r.getOtherDescription(), r.getWorkDone(), r.getOutcome(), r.getNotes(),
                r.getCreatedAt(),
                d == null ? null : d.getId(), d == null ? null : d.getCreatedAt(),
                d == null ? null : d.getPredictedCause(), d == null ? null : d.getPredictedTitle(),
                d == null ? null : d.getConfidence(), agreed(r));
    }

    private static String blankToNull(String s) {
        return s == null || s.isBlank() ? null : s.trim();
    }
}

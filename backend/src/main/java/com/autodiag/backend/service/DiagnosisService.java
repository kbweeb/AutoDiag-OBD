package com.autodiag.backend.service;

import com.autodiag.backend.client.AiServiceClient;
import com.autodiag.backend.dto.DiagnosisRequest;
import com.autodiag.backend.dto.DiagnosisResponse;
import com.autodiag.backend.dto.HealthReport;
import com.autodiag.backend.dto.TelemetryRequest;
import com.autodiag.backend.exception.NotFoundException;
import com.autodiag.backend.model.DiagnosisRecord;
import com.autodiag.backend.model.Vehicle;
import com.autodiag.backend.repository.DiagnosisRecordRepository;
import org.springframework.stereotype.Service;
import tools.jackson.databind.ObjectMapper;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Collects everything known about a vehicle, asks the AI service to explain it, and keeps a record of
 * what it was shown and what it answered (so a later repair can confirm or correct it).
 */
@Service
public class DiagnosisService {

    /** History the AI model looks at. It was trained on 60-day windows. */
    static final int HISTORY_DAYS = 60;
    /** Latest raw readings sent along, from the last week at most. */
    static final int RECENT_READINGS = 300;
    static final int RECENT_WINDOW_MINUTES = 7 * 24 * 60;

    private final VehicleService vehicleService;
    private final TelemetryService telemetryService;
    private final HealthService healthService;
    private final AiServiceClient aiClient;
    private final DiagnosisRecordRepository diagnosisRepository;
    private final ObjectMapper json;

    public DiagnosisService(VehicleService vehicleService, TelemetryService telemetryService,
                            HealthService healthService, AiServiceClient aiClient,
                            DiagnosisRecordRepository diagnosisRepository, ObjectMapper json) {
        this.vehicleService = vehicleService;
        this.telemetryService = telemetryService;
        this.healthService = healthService;
        this.aiClient = aiClient;
        this.diagnosisRepository = diagnosisRepository;
        this.json = json;
    }

    public DiagnosisResponse diagnose(String vehicleId, String question) {
        Vehicle vehicle = vehicleService.find(vehicleId);
        DiagnosisRequest request = buildRequest(vehicle, question, LocalDateTime.now().plusMinutes(1));
        if (request == null) {
            throw new NotFoundException("No telemetry received yet for " + vehicleId);
        }
        DiagnosisResponse response = aiClient.diagnose(request);
        DiagnosisRecord saved = diagnosisRepository.save(toRecord(vehicle, question, request, response));
        return withId(response, saved.getId());
    }

    /**
     * The AI input as it would have looked at {@code until}: only readings before that moment count.
     * Returns null when the vehicle had no readings in the week before.
     */
    DiagnosisRequest buildRequest(Vehicle vehicle, String question, LocalDateTime until) {
        String id = vehicle.getVehicleId();
        List<TelemetryRequest> recent = telemetryService.getReadingsBetween(
                id, until.minusMinutes(RECENT_WINDOW_MINUTES), until, RECENT_READINGS);
        if (recent.isEmpty()) return null;

        TelemetryRequest latest = recent.get(recent.size() - 1);
        Instant activeSince = latest.timestamp().minusSeconds(HealthService.DTC_WINDOW_MINUTES * 60L);
        Set<String> active = new LinkedHashSet<>();
        for (TelemetryRequest t : recent) {
            if (t.dtcs() != null && !t.timestamp().isBefore(activeSince)) active.addAll(t.dtcs());
        }
        HealthReport health = healthService.evaluate(latest, new ArrayList<>(active), latest.timestamp());

        return new DiagnosisRequest(
                id,
                vehicleService.describe(vehicle),
                vehicle.getYear(),
                latest,
                health.activeDtcs(),
                health.alerts(),
                question,
                recent,
                telemetryService.getDailySummaries(id, HISTORY_DAYS, until)
        );
    }

    /** Model input as of {@code until}, as JSON, or null when there is no data before it. */
    String snapshotJson(Vehicle vehicle, LocalDateTime until) {
        DiagnosisRequest request = buildRequest(vehicle, null, until);
        return request == null ? null : json.writeValueAsString(request);
    }

    private DiagnosisRecord toRecord(Vehicle vehicle, String question, DiagnosisRequest request,
                                     DiagnosisResponse response) {
        DiagnosisRecord r = new DiagnosisRecord();
        r.setVehicle(vehicle);
        r.setCreatedAt(response.generatedAt() != null
                ? LocalDateTime.ofInstant(response.generatedAt(), ZoneId.systemDefault()) : LocalDateTime.now());
        r.setQuestion(question);
        r.setSeverity(response.severity());
        r.setPayloadJson(json.writeValueAsString(request));
        Map<String, Object> analysis = response.analysis();
        if (analysis != null) {
            r.setModelVersion(str(analysis.get("modelVersion")));
            if (analysis.get("rootCause") instanceof Map<?, ?> rc) {
                r.setPredictedCause(str(rc.get("id")));
                r.setPredictedTitle(str(rc.get("title")));
                if (rc.get("confidence") instanceof Number n) r.setConfidence(n.doubleValue());
            }
        }
        return r;
    }

    private static String str(Object o) {
        return o == null ? null : o.toString();
    }

    private static DiagnosisResponse withId(DiagnosisResponse r, Long id) {
        return new DiagnosisResponse(r.vehicleId(), r.severity(), r.summary(), r.likelyCauses(),
                r.recommendedActions(), r.references(), r.source(), r.generatedAt(), r.analysis(), r.incident(), id,
                r.writeupId());
    }
}

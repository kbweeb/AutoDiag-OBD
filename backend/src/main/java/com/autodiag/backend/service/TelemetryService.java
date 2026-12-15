package com.autodiag.backend.service;

import com.autodiag.backend.dto.DailySummary;
import com.autodiag.backend.dto.TelemetryRequest;
import com.autodiag.backend.exception.NotFoundException;
import com.autodiag.backend.model.Telemetry;
import com.autodiag.backend.model.Vehicle;
import com.autodiag.backend.repository.TelemetryRepository;
import com.autodiag.backend.repository.VehicleRepository;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;

@Service
public class TelemetryService {

    private static final int MAX_HISTORY_POINTS = 1000;

    private final TelemetryRepository telemetryRepository;
    private final VehicleRepository vehicleRepository;

    public TelemetryService(TelemetryRepository telemetryRepository, VehicleRepository vehicleRepository) {
        this.telemetryRepository = telemetryRepository;
        this.vehicleRepository = vehicleRepository;
    }

    @Transactional
    public TelemetryRequest receiveTelemetry(TelemetryRequest request) {
        // Ensure vehicle exists (first reading auto-registers it)
        Vehicle vehicle = vehicleRepository.findById(request.vehicleId())
                .orElseGet(() -> {
                    Vehicle newVehicle = new Vehicle();
                    newVehicle.setVehicleId(request.vehicleId());
                    return vehicleRepository.save(newVehicle);
                });

        Telemetry telemetry = new Telemetry();
        telemetry.setVehicle(vehicle);
        telemetry.setTimestamp(LocalDateTime.ofInstant(request.timestamp(), ZoneId.systemDefault()));
        telemetry.setRpm(request.rpm());
        telemetry.setSpeedKph(request.speedKph());
        telemetry.setCoolantTempC(request.coolantTempC());
        telemetry.setEngineLoadPct(request.engineLoadPct());
        telemetry.setThrottlePositionPct(request.throttlePositionPct());
        telemetry.setFuelLevelPct(request.fuelLevelPct());
        telemetry.setDtcs(request.dtcs() == null ? new ArrayList<>() : normalise(request.dtcs()));

        telemetryRepository.save(telemetry);

        return request;
    }

    @Transactional(readOnly = true)
    public TelemetryRequest getLatestTelemetry(String vehicleId) {
        Vehicle vehicle = vehicleRepository.findById(vehicleId).orElse(null);
        if (vehicle == null) return null;

        return telemetryRepository.findFirstByVehicleOrderByTimestampDesc(vehicle)
                .map(TelemetryService::toDto)
                .orElse(null);
    }

    /** Readings from the last {@code minutes}, oldest first, capped at {@code limit} points. */
    @Transactional(readOnly = true)
    public List<TelemetryRequest> getHistory(String vehicleId, int minutes, int limit) {
        Vehicle vehicle = vehicleRepository.findById(vehicleId)
                .orElseThrow(() -> new NotFoundException("Unknown vehicle " + vehicleId));

        int safeLimit = Math.max(1, Math.min(limit, MAX_HISTORY_POINTS));
        LocalDateTime since = LocalDateTime.now().minusMinutes(Math.max(1, minutes));

        List<TelemetryRequest> rows = new ArrayList<>(telemetryRepository
                .findByVehicleAndTimestampAfterOrderByTimestampDesc(vehicle, since, PageRequest.of(0, safeLimit))
                .stream()
                .map(TelemetryService::toDto)
                .toList());
        Collections.reverse(rows);
        return rows;
    }

    /** Distinct fault codes reported in the last {@code minutes}. */
    @Transactional(readOnly = true)
    public List<String> getRecentDtcs(String vehicleId, int minutes) {
        Set<String> codes = new LinkedHashSet<>();
        for (TelemetryRequest t : getHistory(vehicleId, minutes, MAX_HISTORY_POINTS)) {
            if (t.dtcs() != null) codes.addAll(t.dtcs());
        }
        return new ArrayList<>(codes);
    }

    /** One aggregated row per day the vehicle reported data in the last {@code days} days, oldest first. */
    @Transactional(readOnly = true)
    public List<DailySummary> getDailySummaries(String vehicleId, int days) {
        return getDailySummaries(vehicleId, days, LocalDateTime.now().plusMinutes(1));
    }

    /** Same, but as of {@code until}: only readings before it count, and the window ends on its day. */
    @Transactional(readOnly = true)
    public List<DailySummary> getDailySummaries(String vehicleId, int days, LocalDateTime until) {
        Vehicle vehicle = vehicleRepository.findById(vehicleId)
                .orElseThrow(() -> new NotFoundException("Unknown vehicle " + vehicleId));
        LocalDateTime since = until.toLocalDate().minusDays(Math.max(0, days - 1)).atStartOfDay();

        Map<LocalDate, Map<String, Long>> codesByDay = new HashMap<>();
        for (Object[] r : telemetryRepository.dailyDtcCounts(vehicle, since, until)) {
            codesByDay.computeIfAbsent((LocalDate) r[0], d -> new TreeMap<>())
                    .put((String) r[1], num(r[2]).longValue());
        }

        List<DailySummary> out = new ArrayList<>();
        for (Object[] r : telemetryRepository.dailySummaries(vehicle, since, until)) {
            LocalDate day = (LocalDate) r[0];
            out.add(new DailySummary(day, lng(r[1]),
                    dbl(r[2]), dbl(r[3]), dbl(r[4]), dbl(r[5]), dbl(r[6]), dbl(r[7]), dbl(r[8]),
                    lng(r[9]), dbl(r[10]), dbl(r[11]), dbl(r[12]), dbl(r[13]), lng(r[14]),
                    lng(r[15]), dbl(r[16]), dbl(r[17]), dbl(r[18]),
                    lng(r[19]), lng(r[20]), lng(r[21]),
                    codesByDay.getOrDefault(day, Map.of())));
        }
        return out;
    }

    /** Up to {@code limit} readings in [from, until), oldest first. */
    @Transactional(readOnly = true)
    public List<TelemetryRequest> getReadingsBetween(String vehicleId, LocalDateTime from, LocalDateTime until, int limit) {
        Vehicle vehicle = vehicleRepository.findById(vehicleId)
                .orElseThrow(() -> new NotFoundException("Unknown vehicle " + vehicleId));
        List<TelemetryRequest> rows = new ArrayList<>(telemetryRepository
                .findByVehicleAndTimestampGreaterThanEqualAndTimestampLessThanOrderByTimestampDesc(
                        vehicle, from, until, PageRequest.of(0, Math.max(1, Math.min(limit, MAX_HISTORY_POINTS))))
                .stream()
                .map(TelemetryService::toDto)
                .toList());
        Collections.reverse(rows);
        return rows;
    }

    private static Number num(Object o) {
        return o == null ? 0 : (Number) o;
    }

    private static long lng(Object o) {
        return num(o).longValue();
    }

    private static Double dbl(Object o) {
        return o == null ? null : ((Number) o).doubleValue();
    }

    private static List<String> normalise(List<String> dtcs) {
        return dtcs.stream()
                .filter(c -> c != null && !c.isBlank())
                .map(c -> c.trim().toUpperCase())
                .distinct()
                .collect(java.util.stream.Collectors.toCollection(ArrayList::new));
    }

    static TelemetryRequest toDto(Telemetry t) {
        return new TelemetryRequest(
                t.getVehicle().getVehicleId(),
                t.getTimestamp().atZone(ZoneId.systemDefault()).toInstant(),
                nz(t.getRpm()),
                nz(t.getSpeedKph()),
                nz(t.getCoolantTempC()),
                nz(t.getEngineLoadPct()),
                nz(t.getThrottlePositionPct()),
                nz(t.getFuelLevelPct()),
                t.getDtcs() == null ? List.of() : List.copyOf(t.getDtcs())
        );
    }

    private static double nz(Double d) {
        return d == null ? 0.0 : d;
    }
}

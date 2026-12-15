package com.autodiag.backend.service;

import com.autodiag.backend.config.HealthThresholds;
import com.autodiag.backend.dto.HealthAlert;
import com.autodiag.backend.dto.HealthReport;
import com.autodiag.backend.dto.TelemetryRequest;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;

/**
 * Rule-based health check. Fast and deterministic, so the dashboard can call it on every refresh;
 * the AI service is only asked when the driver wants an explanation.
 */
@Service
public class HealthService {

    /** Look-back window for "active" fault codes. */
    static final int DTC_WINDOW_MINUTES = 10;

    private final TelemetryService telemetryService;
    private final HealthThresholds limits;

    public HealthService(TelemetryService telemetryService, HealthThresholds limits) {
        this.telemetryService = telemetryService;
        this.limits = limits;
    }

    public HealthReport evaluate(String vehicleId) {
        TelemetryRequest latest = telemetryService.getLatestTelemetry(vehicleId);
        if (latest == null) {
            return new HealthReport(vehicleId, "NO_DATA", 0, false, null, List.of(), List.of());
        }
        List<String> dtcs = telemetryService.getRecentDtcs(vehicleId, DTC_WINDOW_MINUTES);
        return evaluate(latest, dtcs, Instant.now());
    }

    /** Pure function — easy to unit test. */
    HealthReport evaluate(TelemetryRequest t, List<String> dtcs, Instant now) {
        List<HealthAlert> alerts = new ArrayList<>();

        if (t.coolantTempC() >= limits.coolantCriticalC()) {
            alerts.add(new HealthAlert("COOLANT_CRITICAL", "CRITICAL", "coolantTempC",
                    "Engine is overheating. Pull over safely and switch off the engine.", t.coolantTempC()));
        } else if (t.coolantTempC() >= limits.coolantWarnC()) {
            alerts.add(new HealthAlert("COOLANT_HIGH", "WARNING", "coolantTempC",
                    "Coolant temperature is above normal. Check coolant level and radiator fan.", t.coolantTempC()));
        }

        if (t.rpm() >= limits.rpmWarn()) {
            alerts.add(new HealthAlert("RPM_HIGH", "WARNING", "rpm",
                    "Engine speed is very high. Shift up or ease off the throttle.", t.rpm()));
        }

        if (t.fuelLevelPct() <= limits.fuelWarnPct()) {
            alerts.add(new HealthAlert("FUEL_LOW", "WARNING", "fuelLevelPct",
                    "Fuel level is low. Refuel soon.", t.fuelLevelPct()));
        }

        if (t.speedKph() < 1 && t.rpm() > 0 && t.rpm() < 500) {
            alerts.add(new HealthAlert("IDLE_ROUGH", "WARNING", "rpm",
                    "Idle speed is unusually low; the engine may stall.", t.rpm()));
        }

        for (String code : dtcs) {
            alerts.add(new HealthAlert("DTC_" + code, dtcSeverity(code), "dtc",
                    "Fault code " + code + " reported by the ECU.", null));
        }

        boolean online = t.timestamp() != null
                && Duration.between(t.timestamp(), now).getSeconds() <= limits.staleSeconds();

        int score = 100;
        for (HealthAlert a : alerts) {
            score -= switch (a.severity()) {
                case "CRITICAL" -> 40;
                case "WARNING" -> 15;
                default -> 5;
            };
        }
        score = Math.max(0, score);

        String status;
        if (alerts.stream().anyMatch(a -> a.severity().equals("CRITICAL"))) status = "CRITICAL";
        else if (!alerts.isEmpty()) status = "WARNING";
        else status = "OK";
        if (!online && status.equals("OK")) status = "OFFLINE";

        return new HealthReport(t.vehicleId(), status, score, online, t.timestamp(), alerts, dtcs);
    }

    /**
     * Rough severity by DTC family. Misfires (P030x) and catalyst/overheat-related codes are treated
     * as critical because driving on them can damage the engine or catalytic converter.
     */
    static String dtcSeverity(String code) {
        if (code.startsWith("P030") || code.equals("P0217") || code.equals("P0118")
                || code.equals("P0524") || code.equals("P0520")) {
            return "CRITICAL";
        }
        return "WARNING";
    }
}

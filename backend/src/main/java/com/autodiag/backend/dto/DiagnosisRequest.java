package com.autodiag.backend.dto;

import java.util.List;

/**
 * Payload sent to the Python AI service.
 *
 * @param recent       latest raw readings, oldest first (the current drive)
 * @param dailyHistory one aggregated row per day, oldest first, for the trained model's history features
 */
public record DiagnosisRequest(
        String vehicleId,
        String vehicleDescription,
        Integer vehicleYear,
        TelemetryRequest telemetry,
        List<String> dtcs,
        List<HealthAlert> alerts,
        String question,
        List<TelemetryRequest> recent,
        List<DailySummary> dailyHistory
) {}

package com.autodiag.backend.dto;

/**
 * A single problem found by the rule engine, e.g. "coolant too hot" or an active DTC.
 *
 * @param code     short machine-readable id (COOLANT_HIGH, DTC_P0301, ...)
 * @param severity INFO, WARNING or CRITICAL
 * @param metric   telemetry field the alert is about (coolantTempC, dtc, ...)
 * @param message  human-readable explanation shown on the dashboard
 * @param value    the reading that triggered it, if numeric
 */
public record HealthAlert(
        String code,
        String severity,
        String metric,
        String message,
        Double value
) {}

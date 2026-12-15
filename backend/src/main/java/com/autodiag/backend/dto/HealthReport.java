package com.autodiag.backend.dto;

import java.time.Instant;
import java.util.List;

/**
 * Overall health of one vehicle, computed from its latest reading and recent fault codes.
 *
 * @param status OK, WARNING, CRITICAL, OFFLINE or NO_DATA
 * @param score  0-100, where 100 means no issues found
 */
public record HealthReport(
        String vehicleId,
        String status,
        int score,
        boolean online,
        Instant lastSeen,
        List<HealthAlert> alerts,
        List<String> activeDtcs
) {}

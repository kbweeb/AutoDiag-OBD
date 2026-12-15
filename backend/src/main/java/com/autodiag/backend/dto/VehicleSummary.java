package com.autodiag.backend.dto;

import java.time.Instant;

public record VehicleSummary(
        String vehicleId,
        String make,
        String model,
        Integer year,
        Instant lastSeen,
        String status
) {}

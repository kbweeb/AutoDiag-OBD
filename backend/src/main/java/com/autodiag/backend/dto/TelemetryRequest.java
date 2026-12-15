package com.autodiag.backend.dto;

import jakarta.validation.constraints.*;
import java.time.Instant;
import java.util.List;

public record TelemetryRequest(

    @NotBlank
    String vehicleId,

    @NotNull
    Instant timestamp,

    @PositiveOrZero
    double rpm,

    @PositiveOrZero
    double speedKph,

    double coolantTempC,

    @DecimalMin("0.0")
    @DecimalMax("100.0")
    double engineLoadPct,

    @DecimalMin("0.0")
    @DecimalMax("100.0")
    double throttlePositionPct,

    @DecimalMin("0.0")
    @DecimalMax("100.0")
    double fuelLevelPct,

    List<String> dtcs

) {}

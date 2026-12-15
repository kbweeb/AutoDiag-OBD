package com.autodiag.backend.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Size;

public record VehicleUpdateRequest(
        @Size(max = 60) String make,
        @Size(max = 60) String model,
        @Min(1980) @Max(2100) Integer year
) {}

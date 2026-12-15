package com.autodiag.backend.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.PastOrPresent;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

import java.time.LocalDate;

/**
 * Body of POST /api/v1/vehicles/{id}/repairs.
 *
 * @param diagnosisId    the diagnosis this repair answers; when null the latest diagnosis from the 30 days
 *                       before the repair is linked automatically, if there is one
 * @param confirmedCause root-cause id from GET /api/v1/repairs/causes, or "other"
 * @param outcome        FIXED, PARTLY or NOT_FIXED
 */
public record RepairRequest(
        Long diagnosisId,
        @NotNull @PastOrPresent LocalDate repairDate,
        @NotBlank @Size(max = 60) String confirmedCause,
        @Size(max = 120) String confirmedTitle,
        @Size(max = 200) String otherDescription,
        @NotBlank @Size(max = 500) String workDone,
        @NotNull @Pattern(regexp = "FIXED|PARTLY|NOT_FIXED") String outcome,
        @Size(max = 1000) String notes
) {}

package com.autodiag.backend.dto;

import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * A recorded repair, with what the AI had predicted for comparison.
 *
 * @param modelAgreed true/false when a linked diagnosis exists and the confirmed cause is a catalogue cause; else null
 */
public record RepairView(
        Long id,
        String vehicleId,
        LocalDate repairDate,
        String confirmedCause,
        String confirmedTitle,
        String otherDescription,
        String workDone,
        String outcome,
        String notes,
        LocalDateTime createdAt,
        Long diagnosisId,
        LocalDateTime diagnosedAt,
        String predictedCause,
        String predictedTitle,
        Double predictedConfidence,
        Boolean modelAgreed
) {}

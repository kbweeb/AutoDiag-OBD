package com.autodiag.backend.dto;

import com.fasterxml.jackson.annotation.JsonRawValue;

import java.time.LocalDate;

/**
 * One confirmed repair plus the model input from before it: a real training example.
 * Consumed by ai-service: python -m app.ml.train --cases http://localhost:8081/api/v1/training/cases
 *
 * @param payload DiagnosisRequest JSON (the same body /diagnose receives)
 */
public record TrainingCase(
        Long repairId,
        String vehicleId,
        LocalDate repairDate,
        String confirmedCause,
        String outcome,
        Long diagnosisId,
        String predictedCause,
        String modelVersion,
        @JsonRawValue String payload
) {}

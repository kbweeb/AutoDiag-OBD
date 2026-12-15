package com.autodiag.backend.dto;

import java.time.LocalDateTime;

/** A past diagnosis, for picking which one a repair answers. */
public record DiagnosisSummary(
        Long id,
        LocalDateTime createdAt,
        String severity,
        String predictedCause,
        String predictedTitle,
        Double confidence,
        String modelVersion
) {}

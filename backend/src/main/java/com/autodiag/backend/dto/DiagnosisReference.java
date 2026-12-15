package com.autodiag.backend.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

/** A knowledge-base entry the AI used to reach its answer. */
@JsonIgnoreProperties(ignoreUnknown = true)
public record DiagnosisReference(
        String code,
        String title,
        double score
) {}

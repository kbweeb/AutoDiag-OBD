package com.autodiag.backend.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

/** A root cause the AI model knows (see ai-service/app/ml/catalog.py). */
@JsonIgnoreProperties(ignoreUnknown = true)
public record CauseOption(String id, String title, String system) {}

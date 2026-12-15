package com.autodiag.backend.dto;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

import java.time.Instant;
import java.util.List;
import java.util.Map;

/**
 * Result returned by the AI service (and passed straight through to the dashboard).
 *
 * @param analysis trained-model diagnosis and prognosis (root cause, onset, risks...). Passed through
 *                 untouched; its shape is ModelAnalysis in ai-service/app/schemas.py. Null when no model is trained.
 * @param incident what the driver described (crash, flood...) checked against the data; IncidentAnalysis in
 *                 ai-service/app/schemas.py. Null when the question doesn't describe an incident.
 * @param diagnosisId id of the stored diagnosis; pass it when recording the repair that followed
 * @param writeupId   id of the fine-tuned RAG writer's version of the summary, written in the background;
 *                    fetch it with GET /api/v1/writeups/{id}. Null when the writer is off.
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record DiagnosisResponse(
        String vehicleId,
        String severity,
        String summary,
        List<String> likelyCauses,
        List<String> recommendedActions,
        List<DiagnosisReference> references,
        String source,
        Instant generatedAt,
        Map<String, Object> analysis,
        Map<String, Object> incident,
        Long diagnosisId,
        String writeupId
) {}

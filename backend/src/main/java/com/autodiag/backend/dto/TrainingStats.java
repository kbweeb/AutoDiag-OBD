package com.autodiag.backend.dto;

import java.util.Map;

/**
 * How much real feedback has been collected and how often the model got it right.
 *
 * @param agreementRate modelAgreed / judged, or null when nothing can be judged yet
 */
public record TrainingStats(
        long repairs,
        long fixed,
        long usableCases,
        long judged,
        long modelAgreed,
        Double agreementRate,
        Map<String, Long> fixedByCause
) {}

package com.autodiag.backend.dto;

import java.time.LocalDate;
import java.util.Map;

/**
 * One day of a vehicle's telemetry, aggregated for the AI model.
 * Definitions (idle, cruise, ...) must match summarize() in ai-service/app/ml/features.py:
 * <ul>
 *   <li>idle: speed &lt; 2 km/h and rpm &ge; 300</li>
 *   <li>low idle: speed &lt; 2 km/h and 0 &lt; rpm &lt; 500</li>
 *   <li>cruise: speed &ge; 50 km/h</li>
 *   <li>moving stall: speed &gt; 5 km/h and rpm &lt; 300</li>
 *   <li>implausible coolant: below -20 °C or above 130 °C</li>
 *   <li>speed dropout: speed &lt; 1 km/h while rpm &gt; 1800 and load &gt; 40 %</li>
 * </ul>
 * "SqAvg" fields are averages of squares, so the AI side can work out standard deviations.
 */
public record DailySummary(
        LocalDate day,
        long samples,
        Double rpmAvg,
        Double speedAvg,
        Double coolantAvg,
        Double coolantMax,
        Double coolantSqAvg,
        Double loadAvg,
        Double throttleAvg,
        long idleSamples,
        Double idleRpmAvg,
        Double idleRpmSqAvg,
        Double idleCoolantAvg,
        Double idleLoadAvg,
        long lowIdleSamples,
        long cruiseSamples,
        Double cruiseCoolantAvg,
        Double cruiseRpmPerKph,
        Double cruiseLoadAvg,
        long movingStallSamples,
        long implausibleCoolantSamples,
        long speedDropoutSamples,
        Map<String, Long> dtcCounts
) {}

package com.autodiag.backend.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

/** Limits used by the rule engine; override them in application.properties (autodiag.health.*). */
@ConfigurationProperties(prefix = "autodiag.health")
public record HealthThresholds(
        double coolantWarnC,
        double coolantCriticalC,
        double rpmWarn,
        double fuelWarnPct,
        long staleSeconds
) {}

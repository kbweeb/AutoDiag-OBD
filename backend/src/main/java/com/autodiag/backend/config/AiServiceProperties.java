package com.autodiag.backend.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "autodiag.ai")
public record AiServiceProperties(
        String baseUrl,
        int timeoutSeconds
) {}

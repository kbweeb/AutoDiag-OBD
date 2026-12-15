package com.autodiag.backend.service;

import com.autodiag.backend.config.HealthThresholds;
import com.autodiag.backend.dto.HealthReport;
import com.autodiag.backend.dto.TelemetryRequest;
import org.junit.jupiter.api.Test;

import java.time.Instant;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;

class HealthServiceTest {

    private final HealthService service =
            new HealthService(null, new HealthThresholds(100, 108, 4000, 12, 30));

    private TelemetryRequest reading(double rpm, double coolant, double fuel, Instant ts) {
        return new TelemetryRequest("CAR-1", ts, rpm, 40, coolant, 30, 20, fuel, List.of());
    }

    @Test
    void healthyCarIsOk() {
        Instant now = Instant.now();
        HealthReport r = service.evaluate(reading(2000, 90, 60, now), List.of(), now);
        assertEquals("OK", r.status());
        assertEquals(100, r.score());
        assertTrue(r.online());
    }

    @Test
    void overheatingIsCritical() {
        Instant now = Instant.now();
        HealthReport r = service.evaluate(reading(2000, 112, 60, now), List.of(), now);
        assertEquals("CRITICAL", r.status());
        assertEquals("COOLANT_CRITICAL", r.alerts().get(0).code());
    }

    @Test
    void misfireCodeIsCriticalAndLowFuelWarns() {
        Instant now = Instant.now();
        HealthReport r = service.evaluate(reading(2000, 90, 5, now), List.of("P0301"), now);
        assertEquals("CRITICAL", r.status());
        assertEquals(2, r.alerts().size());
        assertEquals(45, r.score());
    }

    @Test
    void staleDataIsOffline() {
        Instant now = Instant.now();
        HealthReport r = service.evaluate(reading(2000, 90, 60, now.minusSeconds(120)), List.of(), now);
        assertEquals("OFFLINE", r.status());
        assertFalse(r.online());
    }
}

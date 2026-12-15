package com.autodiag.backend.controller;

import com.autodiag.backend.dto.TelemetryRequest;
import com.autodiag.backend.service.TelemetryService;
import jakarta.validation.Valid;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/api/v1/telemetry")
public class TelemetryController {

    private final TelemetryService telemetryService;

    public TelemetryController(TelemetryService telemetryService) {
        this.telemetryService = telemetryService;
    }

    /** Called by the ESP32 (or the simulator) every few seconds. */
    @PostMapping
    public ResponseEntity<TelemetryRequest> receiveTelemetry(
            @Valid @RequestBody TelemetryRequest telemetry) {
        return ResponseEntity.ok(telemetryService.receiveTelemetry(telemetry));
    }

    @GetMapping("/{vehicleId}/latest")
    public ResponseEntity<TelemetryRequest> getLatest(@PathVariable String vehicleId) {
        TelemetryRequest telemetry = telemetryService.getLatestTelemetry(vehicleId);
        if (telemetry == null) {
            return ResponseEntity.notFound().build();
        }
        return ResponseEntity.ok(telemetry);
    }

    /** e.g. /api/v1/telemetry/TOYOTA-001/history?minutes=10&limit=300 */
    @GetMapping("/{vehicleId}/history")
    public List<TelemetryRequest> getHistory(
            @PathVariable String vehicleId,
            @RequestParam(defaultValue = "10") int minutes,
            @RequestParam(defaultValue = "300") int limit) {
        return telemetryService.getHistory(vehicleId, minutes, limit);
    }
}

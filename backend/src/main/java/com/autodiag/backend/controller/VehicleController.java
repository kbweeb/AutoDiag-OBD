package com.autodiag.backend.controller;

import com.autodiag.backend.dto.DiagnoseCommand;
import com.autodiag.backend.dto.DiagnosisResponse;
import com.autodiag.backend.dto.HealthReport;
import com.autodiag.backend.dto.VehicleSummary;
import com.autodiag.backend.dto.VehicleUpdateRequest;
import com.autodiag.backend.service.DiagnosisService;
import com.autodiag.backend.service.HealthService;
import com.autodiag.backend.service.VehicleService;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.*;

import java.util.List;

@RestController
@RequestMapping("/api/v1/vehicles")
public class VehicleController {

    private final VehicleService vehicleService;
    private final HealthService healthService;
    private final DiagnosisService diagnosisService;

    public VehicleController(VehicleService vehicleService, HealthService healthService,
                             DiagnosisService diagnosisService) {
        this.vehicleService = vehicleService;
        this.healthService = healthService;
        this.diagnosisService = diagnosisService;
    }

    @GetMapping
    public List<VehicleSummary> list() {
        return vehicleService.listVehicles();
    }

    @GetMapping("/{vehicleId}")
    public VehicleSummary get(@PathVariable String vehicleId) {
        return vehicleService.getVehicle(vehicleId);
    }

    @PutMapping("/{vehicleId}")
    public VehicleSummary update(@PathVariable String vehicleId,
                                 @Valid @RequestBody VehicleUpdateRequest update) {
        return vehicleService.updateVehicle(vehicleId, update);
    }

    @GetMapping("/{vehicleId}/health")
    public HealthReport health(@PathVariable String vehicleId) {
        vehicleService.find(vehicleId); // 404 for unknown vehicles
        return healthService.evaluate(vehicleId);
    }

    @PostMapping("/{vehicleId}/diagnose")
    public DiagnosisResponse diagnose(@PathVariable String vehicleId,
                                      @Valid @RequestBody(required = false) DiagnoseCommand command) {
        return diagnosisService.diagnose(vehicleId, command == null ? null : command.question());
    }
}

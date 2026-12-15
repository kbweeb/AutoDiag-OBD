package com.autodiag.backend.controller;

import com.autodiag.backend.client.AiServiceClient;
import com.autodiag.backend.dto.CauseOption;
import com.autodiag.backend.dto.DiagnosisSummary;
import com.autodiag.backend.dto.RepairRequest;
import com.autodiag.backend.dto.RepairView;
import com.autodiag.backend.dto.TrainingCase;
import com.autodiag.backend.dto.TrainingStats;
import com.autodiag.backend.service.RepairService;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;

import java.util.List;

/** Repair feedback and the training data built from it. */
@RestController
@RequestMapping("/api/v1")
public class RepairController {

    private final RepairService repairService;
    private final AiServiceClient aiClient;

    public RepairController(RepairService repairService, AiServiceClient aiClient) {
        this.repairService = repairService;
        this.aiClient = aiClient;
    }

    @GetMapping("/vehicles/{vehicleId}/repairs")
    public List<RepairView> repairs(@PathVariable String vehicleId) {
        return repairService.list(vehicleId);
    }

    @PostMapping("/vehicles/{vehicleId}/repairs")
    @ResponseStatus(HttpStatus.CREATED)
    public RepairView record(@PathVariable String vehicleId, @Valid @RequestBody RepairRequest request) {
        return repairService.record(vehicleId, request);
    }

    @GetMapping("/vehicles/{vehicleId}/diagnoses")
    public List<DiagnosisSummary> diagnoses(@PathVariable String vehicleId,
                                            @RequestParam(defaultValue = "10") int limit) {
        return repairService.recentDiagnoses(vehicleId, limit);
    }

    /** Root causes the AI model knows, for the "what was actually wrong" picker. */
    @GetMapping("/repairs/causes")
    public List<CauseOption> causes() {
        return aiClient.causes();
    }

    /** Real training examples: python -m app.ml.train --cases http://localhost:8081/api/v1/training/cases */
    @GetMapping("/training/cases")
    public List<TrainingCase> trainingCases(@RequestParam(defaultValue = "false") boolean includeUnfixed) {
        return repairService.trainingCases(includeUnfixed);
    }

    @GetMapping("/training/stats")
    public TrainingStats trainingStats() {
        return repairService.stats();
    }
}

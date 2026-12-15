package com.autodiag.backend.service;

import com.autodiag.backend.dto.HealthReport;
import com.autodiag.backend.dto.VehicleSummary;
import com.autodiag.backend.dto.VehicleUpdateRequest;
import com.autodiag.backend.exception.NotFoundException;
import com.autodiag.backend.model.Vehicle;
import com.autodiag.backend.repository.VehicleRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.Comparator;
import java.util.List;

@Service
public class VehicleService {

    private final VehicleRepository vehicleRepository;
    private final HealthService healthService;

    public VehicleService(VehicleRepository vehicleRepository, HealthService healthService) {
        this.vehicleRepository = vehicleRepository;
        this.healthService = healthService;
    }

    public List<VehicleSummary> listVehicles() {
        return vehicleRepository.findAll().stream()
                .map(this::toSummary)
                .sorted(Comparator.comparing(VehicleSummary::vehicleId))
                .toList();
    }

    public VehicleSummary getVehicle(String vehicleId) {
        return toSummary(find(vehicleId));
    }

    @Transactional
    public VehicleSummary updateVehicle(String vehicleId, VehicleUpdateRequest update) {
        Vehicle v = find(vehicleId);
        if (update.make() != null) v.setMake(update.make());
        if (update.model() != null) v.setModel(update.model());
        if (update.year() != null) v.setYear(update.year());
        return toSummary(vehicleRepository.save(v));
    }

    public Vehicle find(String vehicleId) {
        return vehicleRepository.findById(vehicleId)
                .orElseThrow(() -> new NotFoundException("Unknown vehicle " + vehicleId));
    }

    /** "2015 Toyota Corolla" or just the id when make/model aren't set. */
    public String describe(Vehicle v) {
        String text = String.join(" ",
                v.getYear() == null ? "" : v.getYear().toString(),
                v.getMake() == null ? "" : v.getMake(),
                v.getModel() == null ? "" : v.getModel()).trim().replaceAll("\\s+", " ");
        return text.isEmpty() ? v.getVehicleId() : text;
    }

    private VehicleSummary toSummary(Vehicle v) {
        HealthReport health = healthService.evaluate(v.getVehicleId());
        return new VehicleSummary(v.getVehicleId(), v.getMake(), v.getModel(), v.getYear(),
                health.lastSeen(), health.status());
    }
}

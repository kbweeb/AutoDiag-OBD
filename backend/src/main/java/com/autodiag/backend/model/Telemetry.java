package com.autodiag.backend.model;

import jakarta.persistence.CollectionTable;
import jakarta.persistence.Column;
import jakarta.persistence.ElementCollection;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.Table;
import java.time.LocalDateTime;
import java.util.List;

@Entity
@Table(name = "telemetry")
public class Telemetry {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "vehicle_id", nullable = false)
    private Vehicle vehicle;

    private LocalDateTime timestamp;
    private Double rpm;
    private Double speedKph;
    private Double coolantTempC;
    private Double engineLoadPct;
    private Double throttlePositionPct;
    private Double fuelLevelPct;

    @ElementCollection
    @CollectionTable(name = "telemetry_dtcs", joinColumns = @JoinColumn(name = "telemetry_id"))
    @Column(name = "dtc")
    private List<String> dtcs;

    public Long getId() {
        return id;
    }

    public void setId(Long id) {
        this.id = id;
    }

    public Vehicle getVehicle() {
        return vehicle;
    }

    public void setVehicle(Vehicle vehicle) {
        this.vehicle = vehicle;
    }

    public LocalDateTime getTimestamp() {
        return timestamp;
    }

    public void setTimestamp(LocalDateTime timestamp) {
        this.timestamp = timestamp;
    }

    public Double getRpm() {
        return rpm;
    }

    public void setRpm(Double rpm) {
        this.rpm = rpm;
    }

    public Double getSpeedKph() {
        return speedKph;
    }

    public void setSpeedKph(Double speedKph) {
        this.speedKph = speedKph;
    }

    public Double getCoolantTempC() {
        return coolantTempC;
    }

    public void setCoolantTempC(Double coolantTempC) {
        this.coolantTempC = coolantTempC;
    }

    public Double getEngineLoadPct() {
        return engineLoadPct;
    }

    public void setEngineLoadPct(Double engineLoadPct) {
        this.engineLoadPct = engineLoadPct;
    }

    public Double getThrottlePositionPct() {
        return throttlePositionPct;
    }

    public void setThrottlePositionPct(Double throttlePositionPct) {
        this.throttlePositionPct = throttlePositionPct;
    }

    public Double getFuelLevelPct() {
        return fuelLevelPct;
    }

    public void setFuelLevelPct(Double fuelLevelPct) {
        this.fuelLevelPct = fuelLevelPct;
    }

    public List<String> getDtcs() {
        return dtcs;
    }

    public void setDtcs(List<String> dtcs) {
        this.dtcs = dtcs;
    }
}

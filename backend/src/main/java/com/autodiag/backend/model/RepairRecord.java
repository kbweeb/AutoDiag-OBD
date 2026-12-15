package com.autodiag.backend.model;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.PrePersist;
import jakarta.persistence.Table;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.LocalDate;
import java.time.LocalDateTime;

/** What a mechanic actually found and fixed: the ground truth the AI model learns from. */
@Entity
@Table(name = "repairs")
public class RepairRecord {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "vehicle_id", nullable = false)
    private Vehicle vehicle;

    /** The diagnosis this repair answers, if any. */
    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "diagnosis_id")
    private DiagnosisRecord diagnosis;

    private LocalDateTime createdAt;
    private LocalDate repairDate;

    /** Root-cause id from the AI catalogue (ai-service/app/ml/catalog.py), or "other". */
    private String confirmedCause;
    private String confirmedTitle;

    @Column(length = 200)
    private String otherDescription;

    @Column(length = 500)
    private String workDone;

    /** FIXED, PARTLY or NOT_FIXED. Only FIXED repairs are used as training labels by default. */
    private String outcome;

    @Column(length = 1000)
    private String notes;

    /** Model input as of the repair, when no diagnosis was linked (same JSON shape as a diagnosis payload). */
    @JdbcTypeCode(SqlTypes.LONG32VARCHAR)
    @Column(name = "snapshot_json")
    private String snapshotJson;

    @PrePersist
    protected void onCreate() {
        if (createdAt == null) createdAt = LocalDateTime.now();
    }

    public Long getId() { return id; }
    public Vehicle getVehicle() { return vehicle; }
    public void setVehicle(Vehicle vehicle) { this.vehicle = vehicle; }
    public DiagnosisRecord getDiagnosis() { return diagnosis; }
    public void setDiagnosis(DiagnosisRecord diagnosis) { this.diagnosis = diagnosis; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public LocalDate getRepairDate() { return repairDate; }
    public void setRepairDate(LocalDate repairDate) { this.repairDate = repairDate; }
    public String getConfirmedCause() { return confirmedCause; }
    public void setConfirmedCause(String confirmedCause) { this.confirmedCause = confirmedCause; }
    public String getConfirmedTitle() { return confirmedTitle; }
    public void setConfirmedTitle(String confirmedTitle) { this.confirmedTitle = confirmedTitle; }
    public String getOtherDescription() { return otherDescription; }
    public void setOtherDescription(String otherDescription) { this.otherDescription = otherDescription; }
    public String getWorkDone() { return workDone; }
    public void setWorkDone(String workDone) { this.workDone = workDone; }
    public String getOutcome() { return outcome; }
    public void setOutcome(String outcome) { this.outcome = outcome; }
    public String getNotes() { return notes; }
    public void setNotes(String notes) { this.notes = notes; }
    public String getSnapshotJson() { return snapshotJson; }
    public void setSnapshotJson(String snapshotJson) { this.snapshotJson = snapshotJson; }
}

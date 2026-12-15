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

import java.time.LocalDateTime;

/**
 * A diagnosis the AI gave, with the exact input it saw. When a repair is later recorded against it,
 * the pair (input, confirmed cause) becomes a real training example for the model.
 */
@Entity
@Table(name = "diagnoses")
public class DiagnosisRecord {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "vehicle_id", nullable = false)
    private Vehicle vehicle;

    private LocalDateTime createdAt;

    @Column(length = 500)
    private String question;

    private String severity;
    private String predictedCause;
    private String predictedTitle;
    private Double confidence;
    private String modelVersion;

    /** The DiagnosisRequest sent to the AI service, as JSON. */
    @JdbcTypeCode(SqlTypes.LONG32VARCHAR)
    @Column(name = "payload_json")
    private String payloadJson;

    @PrePersist
    protected void onCreate() {
        if (createdAt == null) createdAt = LocalDateTime.now();
    }

    public Long getId() { return id; }
    public Vehicle getVehicle() { return vehicle; }
    public void setVehicle(Vehicle vehicle) { this.vehicle = vehicle; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime createdAt) { this.createdAt = createdAt; }
    public String getQuestion() { return question; }
    public void setQuestion(String question) { this.question = question; }
    public String getSeverity() { return severity; }
    public void setSeverity(String severity) { this.severity = severity; }
    public String getPredictedCause() { return predictedCause; }
    public void setPredictedCause(String predictedCause) { this.predictedCause = predictedCause; }
    public String getPredictedTitle() { return predictedTitle; }
    public void setPredictedTitle(String predictedTitle) { this.predictedTitle = predictedTitle; }
    public Double getConfidence() { return confidence; }
    public void setConfidence(Double confidence) { this.confidence = confidence; }
    public String getModelVersion() { return modelVersion; }
    public void setModelVersion(String modelVersion) { this.modelVersion = modelVersion; }
    public String getPayloadJson() { return payloadJson; }
    public void setPayloadJson(String payloadJson) { this.payloadJson = payloadJson; }
}

package com.autodiag.backend.repository;

import com.autodiag.backend.model.DiagnosisRecord;
import com.autodiag.backend.model.Vehicle;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

@Repository
public interface DiagnosisRecordRepository extends JpaRepository<DiagnosisRecord, Long> {

    List<DiagnosisRecord> findByVehicleOrderByCreatedAtDesc(Vehicle vehicle, Pageable pageable);

    /** Latest diagnosis in a window, used to link a repair to the diagnosis that preceded it. */
    Optional<DiagnosisRecord> findFirstByVehicleAndCreatedAtBetweenOrderByCreatedAtDesc(
            Vehicle vehicle, LocalDateTime from, LocalDateTime to);
}

package com.autodiag.backend.repository;

import com.autodiag.backend.model.RepairRecord;
import com.autodiag.backend.model.Vehicle;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;

@Repository
public interface RepairRecordRepository extends JpaRepository<RepairRecord, Long> {

    @EntityGraph(attributePaths = {"vehicle", "diagnosis"})
    List<RepairRecord> findByVehicleOrderByRepairDateDescIdDesc(Vehicle vehicle);

    @EntityGraph(attributePaths = {"vehicle", "diagnosis"})
    List<RepairRecord> findAllByOrderByIdAsc();
}

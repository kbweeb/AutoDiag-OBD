package com.autodiag.backend.repository;

import com.autodiag.backend.model.Telemetry;
import com.autodiag.backend.model.Vehicle;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

@Repository
public interface TelemetryRepository extends JpaRepository<Telemetry, Long> {

    Optional<Telemetry> findFirstByVehicleOrderByTimestampDesc(Vehicle vehicle);

    /** Newest first; callers reverse the list when they need chronological order. */
    List<Telemetry> findByVehicleAndTimestampAfterOrderByTimestampDesc(
            Vehicle vehicle, LocalDateTime since, Pageable pageable);

    /** Newest first, in [from, to). */
    List<Telemetry> findByVehicleAndTimestampGreaterThanEqualAndTimestampLessThanOrderByTimestampDesc(
            Vehicle vehicle, LocalDateTime from, LocalDateTime to, Pageable pageable);

    /**
     * Per-day aggregates for the AI model, oldest day first. Column order matches
     * {@link com.autodiag.backend.dto.DailySummary} (without dtcCounts); definitions match
     * summarize() in ai-service/app/ml/features.py.
     */
    @Query("""
            select cast(t.timestamp as LocalDate), count(t),
                   avg(t.rpm), avg(t.speedKph), avg(t.coolantTempC), max(t.coolantTempC),
                   avg(t.coolantTempC * t.coolantTempC), avg(t.engineLoadPct), avg(t.throttlePositionPct),
                   sum(case when t.speedKph < 2 and t.rpm >= 300 then 1 else 0 end),
                   avg(case when t.speedKph < 2 and t.rpm >= 300 then t.rpm end),
                   avg(case when t.speedKph < 2 and t.rpm >= 300 then t.rpm * t.rpm end),
                   avg(case when t.speedKph < 2 and t.rpm >= 300 then t.coolantTempC end),
                   avg(case when t.speedKph < 2 and t.rpm >= 300 then t.engineLoadPct end),
                   sum(case when t.speedKph < 2 and t.rpm > 0 and t.rpm < 500 then 1 else 0 end),
                   sum(case when t.speedKph >= 50 then 1 else 0 end),
                   avg(case when t.speedKph >= 50 then t.coolantTempC end),
                   avg(case when t.speedKph >= 50 then t.rpm / t.speedKph end),
                   avg(case when t.speedKph >= 50 then t.engineLoadPct end),
                   sum(case when t.speedKph > 5 and t.rpm < 300 then 1 else 0 end),
                   sum(case when t.coolantTempC < -20 or t.coolantTempC > 130 then 1 else 0 end),
                   sum(case when t.speedKph < 1 and t.rpm > 1800 and t.engineLoadPct > 40 then 1 else 0 end)
            from Telemetry t
            where t.vehicle = :vehicle and t.timestamp >= :since and t.timestamp < :until
            group by cast(t.timestamp as LocalDate)
            order by cast(t.timestamp as LocalDate)
            """)
    List<Object[]> dailySummaries(@Param("vehicle") Vehicle vehicle, @Param("since") LocalDateTime since,
                                  @Param("until") LocalDateTime until);

    /** (day, code, readings that carried the code) for every fault code reported in [since, until). */
    @Query("""
            select cast(t.timestamp as LocalDate), d, count(t)
            from Telemetry t join t.dtcs d
            where t.vehicle = :vehicle and t.timestamp >= :since and t.timestamp < :until
            group by cast(t.timestamp as LocalDate), d
            """)
    List<Object[]> dailyDtcCounts(@Param("vehicle") Vehicle vehicle, @Param("since") LocalDateTime since,
                                  @Param("until") LocalDateTime until);
}

namespace AutoDiag.Models
{
    // Mirrors the JSON returned by the Spring Boot backend (camelCase via System.Text.Json web defaults).

    public record TelemetryDto(
        string VehicleId,
        DateTimeOffset Timestamp,
        double Rpm,
        double SpeedKph,
        double CoolantTempC,
        double EngineLoadPct,
        double ThrottlePositionPct,
        double FuelLevelPct,
        List<string>? Dtcs);

    public record HealthAlertDto(
        string Code,
        string Severity,
        string? Metric,
        string Message,
        double? Value);

    public record HealthReportDto(
        string VehicleId,
        string Status,
        int Score,
        bool Online,
        DateTimeOffset? LastSeen,
        List<HealthAlertDto> Alerts,
        List<string> ActiveDtcs);

    public record VehicleSummaryDto(
        string VehicleId,
        string? Make,
        string? Model,
        int? Year,
        DateTimeOffset? LastSeen,
        string Status)
    {
        public string DisplayName
        {
            get
            {
                var name = string.Join(" ", new[] { Year?.ToString(), Make, Model }
                    .Where(s => !string.IsNullOrWhiteSpace(s)));
                return string.IsNullOrWhiteSpace(name) ? VehicleId : name;
            }
        }
    }

    public record DiagnosisReferenceDto(string Code, string Title, double Score);

    public record DiagnosisDto(
        string VehicleId,
        string Severity,
        string Summary,
        List<string> LikelyCauses,
        List<string> RecommendedActions,
        List<DiagnosisReferenceDto> References,
        string Source,
        DateTimeOffset GeneratedAt,
        ModelAnalysisDto? Analysis = null,
        IncidentDto? Incident = null,
        long? DiagnosisId = null,
        string? WriteupId = null);

    /// <summary>Fine-tuned RAG writer's version of the summary (GET /api/v1/writeups/{id}).</summary>
    public record WriteupDto(string Id, string Status, string? Text = null, string? Reason = null,
        double? Seconds = null, string? Model = null);

    // ---- What the driver said happened (ai-service/app/schemas.py: IncidentAnalysis) ----

    public record PartFindingDto(
        string Id, string Name, string Status, string Why, List<string> Evidence, string Inspect, bool Critical)
    {
        public bool LikelyDamaged => Status == "likely_damaged";
    }

    public record IncidentDto(
        string Type, string Title, double Confidence, string? Zone, bool ZoneAssumed, string? ImpactSeverity,
        bool AirbagsDeployed, DateOnly? OccurredOn, int? DaysAgo, string Severity, string Summary,
        List<PartFindingDto> Parts, List<string> Safety, List<string> FollowUps);

    // ---- Trained-model analysis (ai-service/app/schemas.py: ModelAnalysis) ----

    public record CauseScoreDto(string Id, string Title, string System, double Confidence);

    public record RootCauseDto(
        string Id, string Title, string System, double Confidence,
        string Mechanism, List<string> Contributing, List<string> Evidence);

    public record OnsetDto(
        DateOnly? EstimatedDate, double? DaysAgo, bool BeforeHistory,
        string? FirstCode, DateOnly? FirstCodeDate, string Description);

    public record RiskDto(string System, string Title, double Probability, int HorizonDays);

    public record PrognosisDto(
        string Outlook, double? DaysToCritical, string? CriticalMeaning,
        List<RiskDto> Risks, List<string> Trends);

    public record ModelAnalysisDto(
        string ModelVersion,
        RootCauseDto RootCause,
        List<CauseScoreDto> Alternatives,
        string Severity,
        double FaultProgress,
        bool LowConfidence,
        OnsetDto Onset,
        List<string> Actions,
        PrognosisDto Prognosis,
        int HistoryDays,
        string Disclaimer)
    {
        public bool IsHealthy => RootCause.Id == "healthy";
    }

    public record DiagnoseCommand(string? Question);

    // ---- Repair feedback (backend RepairController) ----

    public record CauseOptionDto(string Id, string Title, string System);

    public record DiagnosisSummaryDto(
        long Id, DateTime CreatedAt, string? Severity, string? PredictedCause,
        string? PredictedTitle, double? Confidence, string? ModelVersion);

    public record RepairDto(
        long Id, string VehicleId, DateOnly RepairDate, string ConfirmedCause, string? ConfirmedTitle,
        string? OtherDescription, string WorkDone, string Outcome, string? Notes, DateTime CreatedAt,
        long? DiagnosisId, DateTime? DiagnosedAt, string? PredictedCause, string? PredictedTitle,
        double? PredictedConfidence, bool? ModelAgreed)
    {
        public string CauseLabel => ConfirmedCause == "other"
            ? (OtherDescription ?? "Other")
            : (ConfirmedTitle ?? ConfirmedCause);
    }

    /// <summary>Body of POST /api/v1/vehicles/{id}/repairs.</summary>
    public record RepairCreateDto(
        long? DiagnosisId, DateOnly RepairDate, string ConfirmedCause, string? ConfirmedTitle,
        string? OtherDescription, string WorkDone, string Outcome, string? Notes);

    /// <summary>Body of PUT /api/v1/vehicles/{id}. Null fields are left unchanged by the backend.</summary>
    public record VehicleUpdateDto(string? Make, string? Model, int? Year);

    /// <summary>What the dashboard page polls for: newest reading plus the rule-engine verdict.</summary>
    public record LiveSnapshot(TelemetryDto? Telemetry, HealthReportDto? Health);
}

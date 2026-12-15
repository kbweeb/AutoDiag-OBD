using AutoDiag.Models;

namespace AutoDiag.Services
{
    public interface IBackendApiClient
    {
        Task<List<VehicleSummaryDto>> GetVehiclesAsync(CancellationToken ct = default);
        Task<VehicleSummaryDto?> GetVehicleAsync(string vehicleId, CancellationToken ct = default);
        Task<TelemetryDto?> GetLatestAsync(string vehicleId, CancellationToken ct = default);
        Task<List<TelemetryDto>> GetHistoryAsync(string vehicleId, int minutes, int limit, CancellationToken ct = default);
        Task<HealthReportDto?> GetHealthAsync(string vehicleId, CancellationToken ct = default);
        Task<DiagnosisDto> DiagnoseAsync(string vehicleId, string? question, CancellationToken ct = default);

        /// <summary>Saves make/model/year. Returns null when the vehicle doesn't exist.</summary>
        Task<VehicleSummaryDto?> UpdateVehicleAsync(string vehicleId, VehicleUpdateDto update, CancellationToken ct = default);

        Task<List<RepairDto>> GetRepairsAsync(string vehicleId, CancellationToken ct = default);
        Task<WriteupDto?> GetWriteupAsync(string writeupId, CancellationToken ct = default);
        Task<List<DiagnosisSummaryDto>> GetDiagnosesAsync(string vehicleId, int limit, CancellationToken ct = default);

        /// <summary>Root causes the AI knows. Throws BackendUnavailableException when the AI service is down.</summary>
        Task<List<CauseOptionDto>> GetCausesAsync(CancellationToken ct = default);

        /// <summary>Records a repair. Returns null for an unknown vehicle; throws with status 400 on bad input.</summary>
        Task<RepairDto?> CreateRepairAsync(string vehicleId, RepairCreateDto repair, CancellationToken ct = default);
    }

    /// <summary>Thrown when the Spring Boot backend (or the AI service behind it) can't be reached.</summary>
    public class BackendUnavailableException : Exception
    {
        public int StatusCode { get; }

        public BackendUnavailableException(string message, int statusCode = 503, Exception? inner = null)
            : base(message, inner)
        {
            StatusCode = statusCode;
        }
    }
}

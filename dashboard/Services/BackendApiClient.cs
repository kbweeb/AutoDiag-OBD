using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using AutoDiag.Models;
using Microsoft.Extensions.Options;

namespace AutoDiag.Services
{
    /// <summary>Typed HttpClient for the Spring Boot REST API (/api/v1/...).</summary>
    public class BackendApiClient : IBackendApiClient
    {
        private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

        private readonly HttpClient _http;
        private readonly AutoDiagOptions _options;

        public BackendApiClient(HttpClient http, IOptions<AutoDiagOptions> options)
        {
            _http = http;
            _options = options.Value;
        }

        public async Task<List<VehicleSummaryDto>> GetVehiclesAsync(CancellationToken ct = default)
            => await GetAsync<List<VehicleSummaryDto>>("api/v1/vehicles", ct) ?? new();

        public Task<VehicleSummaryDto?> GetVehicleAsync(string vehicleId, CancellationToken ct = default)
            => GetAsync<VehicleSummaryDto>($"api/v1/vehicles/{Uri.EscapeDataString(vehicleId)}", ct);

        public Task<TelemetryDto?> GetLatestAsync(string vehicleId, CancellationToken ct = default)
            => GetAsync<TelemetryDto>($"api/v1/telemetry/{Uri.EscapeDataString(vehicleId)}/latest", ct);

        public async Task<List<TelemetryDto>> GetHistoryAsync(string vehicleId, int minutes, int limit, CancellationToken ct = default)
            => await GetAsync<List<TelemetryDto>>(
                   $"api/v1/telemetry/{Uri.EscapeDataString(vehicleId)}/history?minutes={minutes}&limit={limit}", ct)
               ?? new();

        public Task<HealthReportDto?> GetHealthAsync(string vehicleId, CancellationToken ct = default)
            => GetAsync<HealthReportDto>($"api/v1/vehicles/{Uri.EscapeDataString(vehicleId)}/health", ct);

        public async Task<DiagnosisDto> DiagnoseAsync(string vehicleId, string? question, CancellationToken ct = default)
        {
            using var cts = CancellationTokenSource.CreateLinkedTokenSource(ct);
            cts.CancelAfter(TimeSpan.FromSeconds(_options.DiagnoseTimeoutSeconds));
            try
            {
                var response = await _http.PostAsJsonAsync(
                    $"api/v1/vehicles/{Uri.EscapeDataString(vehicleId)}/diagnose",
                    new DiagnoseCommand(question), Json, cts.Token);

                if (!response.IsSuccessStatusCode)
                {
                    throw new BackendUnavailableException(
                        await ReadErrorMessageAsync(response, cts.Token), (int)response.StatusCode);
                }
                return (await response.Content.ReadFromJsonAsync<DiagnosisDto>(Json, cts.Token))!;
            }
            catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException)
            {
                throw new BackendUnavailableException(
                    $"Could not reach the backend at {_http.BaseAddress}. Is Spring Boot running?", 503, ex);
            }
        }

        public async Task<VehicleSummaryDto?> UpdateVehicleAsync(string vehicleId, VehicleUpdateDto update, CancellationToken ct = default)
        {
            try
            {
                using var response = await _http.PutAsJsonAsync(
                    $"api/v1/vehicles/{Uri.EscapeDataString(vehicleId)}", update, Json, ct);
                if (response.StatusCode == HttpStatusCode.NotFound) return null;
                if (!response.IsSuccessStatusCode)
                {
                    throw new BackendUnavailableException(
                        await ReadErrorMessageAsync(response, ct), (int)response.StatusCode);
                }
                return await response.Content.ReadFromJsonAsync<VehicleSummaryDto>(Json, ct);
            }
            catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException)
            {
                throw new BackendUnavailableException(
                    $"Could not reach the backend at {_http.BaseAddress}. Is Spring Boot running?", 503, ex);
            }
        }

        public async Task<List<RepairDto>> GetRepairsAsync(string vehicleId, CancellationToken ct = default)
            => await GetAsync<List<RepairDto>>($"api/v1/vehicles/{Uri.EscapeDataString(vehicleId)}/repairs", ct) ?? new();

        public Task<WriteupDto?> GetWriteupAsync(string writeupId, CancellationToken ct = default)
            => GetAsync<WriteupDto>($"api/v1/writeups/{Uri.EscapeDataString(writeupId)}", ct);

        public async Task<List<DiagnosisSummaryDto>> GetDiagnosesAsync(string vehicleId, int limit, CancellationToken ct = default)
            => await GetAsync<List<DiagnosisSummaryDto>>(
                   $"api/v1/vehicles/{Uri.EscapeDataString(vehicleId)}/diagnoses?limit={limit}", ct) ?? new();

        public async Task<List<CauseOptionDto>> GetCausesAsync(CancellationToken ct = default)
            => await GetAsync<List<CauseOptionDto>>("api/v1/repairs/causes", ct) ?? new();

        public async Task<RepairDto?> CreateRepairAsync(string vehicleId, RepairCreateDto repair, CancellationToken ct = default)
        {
            try
            {
                using var response = await _http.PostAsJsonAsync(
                    $"api/v1/vehicles/{Uri.EscapeDataString(vehicleId)}/repairs", repair, Json, ct);
                if (response.StatusCode == HttpStatusCode.NotFound) return null;
                if (!response.IsSuccessStatusCode)
                {
                    throw new BackendUnavailableException(
                        await ReadErrorMessageAsync(response, ct), (int)response.StatusCode);
                }
                return await response.Content.ReadFromJsonAsync<RepairDto>(Json, ct);
            }
            catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException)
            {
                throw new BackendUnavailableException(
                    $"Could not reach the backend at {_http.BaseAddress}. Is Spring Boot running?", 503, ex);
            }
        }

        /// <summary>GET that returns null on 404 and throws BackendUnavailableException when the backend is down.</summary>
        private async Task<T?> GetAsync<T>(string path, CancellationToken ct)
        {
            try
            {
                using var response = await _http.GetAsync(path, ct);
                if (response.StatusCode == HttpStatusCode.NotFound) return default;
                if (!response.IsSuccessStatusCode)
                {
                    throw new BackendUnavailableException(
                        await ReadErrorMessageAsync(response, ct), (int)response.StatusCode);
                }
                return await response.Content.ReadFromJsonAsync<T>(Json, ct);
            }
            catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException)
            {
                throw new BackendUnavailableException(
                    $"Could not reach the backend at {_http.BaseAddress}. Is Spring Boot running?", 503, ex);
            }
        }

        private static async Task<string> ReadErrorMessageAsync(HttpResponseMessage response, CancellationToken ct)
        {
            try
            {
                var body = await response.Content.ReadFromJsonAsync<JsonElement>(Json, ct);
                if (body.ValueKind == JsonValueKind.Object && body.TryGetProperty("message", out var msg)
                    && msg.ValueKind == JsonValueKind.String)
                {
                    return msg.GetString()!;
                }
            }
            catch (JsonException) { }
            return $"Backend returned {(int)response.StatusCode} {response.ReasonPhrase}";
        }
    }
}

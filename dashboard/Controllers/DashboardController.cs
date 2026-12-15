using AutoDiag.Models;
using AutoDiag.Services;
using Microsoft.AspNetCore.Mvc;
using Microsoft.Extensions.Options;

namespace AutoDiag.Controllers
{
    /// <summary>
    /// Live dashboard page plus small JSON endpoints the page polls. The browser (phone) only ever
    /// talks to this app; this app talks to Spring Boot, so the phone never needs the backend's address.
    /// </summary>
    public class DashboardController : Controller
    {
        private readonly IBackendApiClient _backend;
        private readonly AutoDiagOptions _options;

        public DashboardController(IBackendApiClient backend, IOptions<AutoDiagOptions> options)
        {
            _backend = backend;
            _options = options.Value;
        }

        // GET /Dashboard/Index/TOYOTA-001
        public async Task<IActionResult> Index(string id, CancellationToken ct)
        {
            if (string.IsNullOrWhiteSpace(id)) return RedirectToAction("Index", "Vehicles");

            string displayName = id;
            try
            {
                var vehicle = await _backend.GetVehicleAsync(id, ct);
                if (vehicle != null) displayName = vehicle.DisplayName;
            }
            catch (BackendUnavailableException)
            {
                // page still loads; the live panel shows the connection error
            }

            return View(new DashboardViewModel
            {
                VehicleId = id,
                DisplayName = displayName,
                RefreshSeconds = Math.Max(1, _options.RefreshSeconds),
                HistoryMinutes = Math.Max(1, _options.HistoryMinutes)
            });
        }

        [HttpGet("/dash/api/{id}/live")]
        public async Task<IActionResult> Live(string id, CancellationToken ct)
        {
            try
            {
                var latestTask = _backend.GetLatestAsync(id, ct);
                var healthTask = _backend.GetHealthAsync(id, ct);
                await Task.WhenAll(latestTask, healthTask);
                return Json(new LiveSnapshot(latestTask.Result, healthTask.Result));
            }
            catch (BackendUnavailableException ex)
            {
                return Problem(ex.Message, statusCode: ex.StatusCode);
            }
        }

        [HttpGet("/dash/api/{id}/history")]
        public async Task<IActionResult> History(string id, int minutes = 10, int limit = 300, CancellationToken ct = default)
        {
            try
            {
                return Json(await _backend.GetHistoryAsync(id, minutes, limit, ct));
            }
            catch (BackendUnavailableException ex)
            {
                return Problem(ex.Message, statusCode: ex.StatusCode);
            }
        }

        // GET /dash/api/writeup/{writeupId}: polled by the page until the AI writer is done
        [HttpGet("/dash/api/writeup/{writeupId}")]
        public async Task<IActionResult> Writeup(string writeupId, CancellationToken ct)
        {
            try
            {
                var w = await _backend.GetWriteupAsync(writeupId, ct);
                return w is null ? NotFound() : Json(w);
            }
            catch (BackendUnavailableException ex)
            {
                return Problem(ex.Message, statusCode: ex.StatusCode);
            }
        }

        [HttpPost("/dash/api/{id}/diagnose")]
        [IgnoreAntiforgeryToken]
        public async Task<IActionResult> Diagnose(string id, [FromBody] DiagnoseCommand? command, CancellationToken ct)
        {
            try
            {
                return Json(await _backend.DiagnoseAsync(id, command?.Question, ct));
            }
            catch (BackendUnavailableException ex)
            {
                return Problem(ex.Message, statusCode: ex.StatusCode);
            }
        }
    }
}

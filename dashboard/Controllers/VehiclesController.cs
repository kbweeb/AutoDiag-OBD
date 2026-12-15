using AutoDiag.Models;
using AutoDiag.Services;
using Microsoft.AspNetCore.Mvc;
using Microsoft.Extensions.Options;

namespace AutoDiag.Controllers
{
    /// <summary>Server-rendered vehicle pages: fleet list, details, edit, history and AI diagnosis.</summary>
    public class VehiclesController : Controller
    {
        private readonly IBackendApiClient _backend;
        private readonly AutoDiagOptions _options;

        public VehiclesController(IBackendApiClient backend, IOptions<AutoDiagOptions> options)
        {
            _backend = backend;
            _options = options.Value;
        }

        // GET /Vehicles
        public async Task<IActionResult> Index(CancellationToken ct)
        {
            var model = new FleetViewModel { BackendUrl = _options.BackendBaseUrl };
            try
            {
                model.Vehicles = (await _backend.GetVehiclesAsync(ct))
                    .OrderBy(v => StatusRank(v.Status)).ThenBy(v => v.VehicleId).ToList();
            }
            catch (BackendUnavailableException ex)
            {
                model.BackendError = ex.Message;
            }
            return View(model);
        }

        // GET /Vehicles/Details/TOYOTA-001
        public async Task<IActionResult> Details(string id, CancellationToken ct)
        {
            if (string.IsNullOrWhiteSpace(id)) return RedirectToAction(nameof(Index));
            try
            {
                var vehicle = await _backend.GetVehicleAsync(id, ct);
                if (vehicle == null) return VehicleNotFound(id);

                var healthTask = _backend.GetHealthAsync(id, ct);
                var latestTask = _backend.GetLatestAsync(id, ct);
                await Task.WhenAll(healthTask, latestTask);

                return View(new VehicleDetailsViewModel
                {
                    Vehicle = vehicle,
                    Health = healthTask.Result,
                    Latest = latestTask.Result
                });
            }
            catch (BackendUnavailableException ex)
            {
                return BackendDown(ex);
            }
        }

        // GET /Vehicles/Edit/TOYOTA-001
        public async Task<IActionResult> Edit(string id, CancellationToken ct)
        {
            if (string.IsNullOrWhiteSpace(id)) return RedirectToAction(nameof(Index));
            try
            {
                var vehicle = await _backend.GetVehicleAsync(id, ct);
                if (vehicle == null) return VehicleNotFound(id);
                return View(new VehicleEditModel
                {
                    VehicleId = vehicle.VehicleId,
                    Make = vehicle.Make,
                    Model = vehicle.Model,
                    Year = vehicle.Year
                });
            }
            catch (BackendUnavailableException ex)
            {
                return BackendDown(ex);
            }
        }

        // POST /Vehicles/Edit/TOYOTA-001
        [HttpPost]
        [ValidateAntiForgeryToken]
        public async Task<IActionResult> Edit(string id, VehicleEditModel form, CancellationToken ct)
        {
            form.VehicleId = id;
            if (!ModelState.IsValid) return View(form);

            try
            {
                // Empty text boxes clear the field ("" instead of null, which the backend treats as "no change").
                var saved = await _backend.UpdateVehicleAsync(id,
                    new VehicleUpdateDto(form.Make?.Trim() ?? "", form.Model?.Trim() ?? "", form.Year), ct);
                if (saved == null) return VehicleNotFound(id);

                TempData["Flash"] = $"Saved {saved.DisplayName}.";
                return RedirectToAction(nameof(Details), new { id });
            }
            catch (BackendUnavailableException ex)
            {
                ModelState.AddModelError(string.Empty, ex.Message);
                return View(form);
            }
        }

        // GET /Vehicles/History/TOYOTA-001?minutes=30
        public async Task<IActionResult> History(string id, int minutes = 30, int limit = 200, CancellationToken ct = default)
        {
            if (string.IsNullOrWhiteSpace(id)) return RedirectToAction(nameof(Index));
            minutes = Math.Clamp(minutes, 1, 1440);
            limit = Math.Clamp(limit, 10, 1000);

            var model = new HistoryViewModel { VehicleId = id, DisplayName = id, Minutes = minutes, Limit = limit };
            try
            {
                var vehicle = await _backend.GetVehicleAsync(id, ct);
                if (vehicle == null) return VehicleNotFound(id);
                model.DisplayName = vehicle.DisplayName;
                model.Readings = (await _backend.GetHistoryAsync(id, minutes, limit, ct))
                    .OrderByDescending(r => r.Timestamp).ToList();
            }
            catch (BackendUnavailableException ex)
            {
                model.BackendError = ex.Message;
            }
            return View(model);
        }

        // GET /Vehicles/Diagnose/TOYOTA-001
        public async Task<IActionResult> Diagnose(string id, CancellationToken ct)
        {
            if (string.IsNullOrWhiteSpace(id)) return RedirectToAction(nameof(Index));
            try
            {
                var vehicle = await _backend.GetVehicleAsync(id, ct);
                if (vehicle == null) return VehicleNotFound(id);
                return View(new DiagnoseViewModel { VehicleId = id, DisplayName = vehicle.DisplayName });
            }
            catch (BackendUnavailableException ex)
            {
                return BackendDown(ex);
            }
        }

        // POST /Vehicles/Diagnose/TOYOTA-001
        [HttpPost]
        [ValidateAntiForgeryToken]
        public async Task<IActionResult> Diagnose(string id, DiagnoseViewModel form, CancellationToken ct)
        {
            form.VehicleId = id;
            form.DisplayName = id;
            if (!ModelState.IsValid) return View(form);

            try
            {
                var vehicle = await _backend.GetVehicleAsync(id, ct);
                if (vehicle == null) return VehicleNotFound(id);
                form.DisplayName = vehicle.DisplayName;
                var question = string.IsNullOrWhiteSpace(form.Question) ? null : form.Question.Trim();
                form.Result = await _backend.DiagnoseAsync(id, question, ct);
            }
            catch (BackendUnavailableException ex)
            {
                form.Error = ex.Message;
            }
            return View(form);
        }

        // GET /Vehicles/Repairs/TOYOTA-001?diagnosisId=12
        public async Task<IActionResult> Repairs(string id, long? diagnosisId, CancellationToken ct)
        {
            if (string.IsNullOrWhiteSpace(id)) return RedirectToAction(nameof(Index));
            var model = new RepairsViewModel { VehicleId = id, DisplayName = id };
            model.Form.DiagnosisId = diagnosisId;
            try
            {
                var vehicle = await _backend.GetVehicleAsync(id, ct);
                if (vehicle == null) return VehicleNotFound(id);
                model.DisplayName = vehicle.DisplayName;
                await LoadRepairsPageAsync(model, ct);
                // pre-select what the AI said, so a correct diagnosis is one click to confirm
                var linked = model.Diagnoses.FirstOrDefault(d => d.Id == diagnosisId);
                if (linked?.PredictedCause != null && model.Causes.Any(c => c.Id == linked.PredictedCause))
                    model.Form.ConfirmedCause = linked.PredictedCause;
            }
            catch (BackendUnavailableException ex)
            {
                model.BackendError = ex.Message;
            }
            return View(model);
        }

        // POST /Vehicles/Repairs/TOYOTA-001
        [HttpPost]
        [ValidateAntiForgeryToken]
        public async Task<IActionResult> Repairs(string id, [Bind(Prefix = "Form")] RepairFormModel form, CancellationToken ct)
        {
            var model = new RepairsViewModel { VehicleId = id, DisplayName = id, Form = form };
            try
            {
                var vehicle = await _backend.GetVehicleAsync(id, ct);
                if (vehicle == null) return VehicleNotFound(id);
                model.DisplayName = vehicle.DisplayName;
                await LoadRepairsPageAsync(model, ct);
                if (!ModelState.IsValid) return View(model);

                var title = model.Causes.FirstOrDefault(c => c.Id == form.ConfirmedCause)?.Title;
                var saved = await _backend.CreateRepairAsync(id, new RepairCreateDto(
                    form.DiagnosisId, form.RepairDate, form.ConfirmedCause!, title,
                    form.ConfirmedCause == "other" ? form.OtherDescription?.Trim() : null,
                    form.WorkDone!.Trim(), form.Outcome, string.IsNullOrWhiteSpace(form.Notes) ? null : form.Notes.Trim()), ct);
                if (saved == null) return VehicleNotFound(id);

                TempData["Flash"] = saved.ModelAgreed switch
                {
                    true => "Repair saved. The AI had this one right.",
                    false => $"Repair saved. The AI had said \"{saved.PredictedTitle}\"; this correction will be used to retrain it.",
                    _ => "Repair saved. It will be used to retrain the AI.",
                };
                return RedirectToAction(nameof(Repairs), new { id });
            }
            catch (BackendUnavailableException ex) when (ex.StatusCode == 400)
            {
                ModelState.AddModelError(string.Empty, ex.Message);
                return View(model);
            }
            catch (BackendUnavailableException ex)
            {
                model.BackendError = ex.Message;
                return View(model);
            }
        }

        private async Task LoadRepairsPageAsync(RepairsViewModel model, CancellationToken ct)
        {
            var repairsTask = _backend.GetRepairsAsync(model.VehicleId, ct);
            var diagnosesTask = _backend.GetDiagnosesAsync(model.VehicleId, 10, ct);
            await Task.WhenAll(repairsTask, diagnosesTask);
            model.Repairs = repairsTask.Result;
            model.Diagnoses = diagnosesTask.Result;
            try
            {
                model.Causes = await _backend.GetCausesAsync(ct);
            }
            catch (BackendUnavailableException)
            {
                model.CausesUnavailable = true; // AI service down: only "something else" can be picked
            }
        }

        private static int StatusRank(string status) => status.ToUpperInvariant() switch
        {
            "CRITICAL" => 0,
            "WARNING" => 1,
            "OK" => 2,
            _ => 3
        };

        private IActionResult VehicleNotFound(string id)
        {
            Response.StatusCode = StatusCodes.Status404NotFound;
            ViewData["Title"] = "Vehicle not found";
            ViewData["Message"] = $"There is no vehicle called \"{id}\".";
            return View("Problem");
        }

        private IActionResult BackendDown(BackendUnavailableException ex)
        {
            Response.StatusCode = ex.StatusCode is >= 400 and < 600 ? ex.StatusCode : 503;
            ViewData["Title"] = "Backend not reachable";
            ViewData["Message"] = ex.Message;
            ViewData["BackendUrl"] = _options.BackendBaseUrl;
            return View("Problem");
        }
    }
}

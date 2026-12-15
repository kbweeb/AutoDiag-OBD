using AutoDiag.Models;
using AutoDiag.Services;
using Microsoft.AspNetCore.Mvc;
using Microsoft.Extensions.Options;
using System.Diagnostics;

namespace AutoDiag.Controllers
{
    public class HomeController : Controller
    {
        private readonly IBackendApiClient _backend;
        private readonly AutoDiagOptions _options;

        public HomeController(IBackendApiClient backend, IOptions<AutoDiagOptions> options)
        {
            _backend = backend;
            _options = options.Value;
        }

        /// <summary>Vehicle list. With exactly one vehicle, jump straight to its live dashboard.</summary>
        public async Task<IActionResult> Index(bool list = false, CancellationToken ct = default)
        {
            var model = new HomeViewModel { BackendUrl = _options.BackendBaseUrl };
            try
            {
                model.Vehicles = await _backend.GetVehiclesAsync(ct);
                if (model.Vehicles.Count == 1 && !list)
                {
                    return RedirectToAction("Index", "Dashboard", new { id = model.Vehicles[0].VehicleId });
                }
                if (model.Vehicles.Count > 0) return RedirectToAction("Index", "Vehicles");
            }
            catch (BackendUnavailableException ex)
            {
                model.BackendError = ex.Message;
            }
            return View(model);
        }

        public IActionResult Privacy()
        {
            return View();
        }

        [ResponseCache(Duration = 0, Location = ResponseCacheLocation.None, NoStore = true)]
        public IActionResult Error()
        {
            return View(new ErrorViewModel { RequestId = Activity.Current?.Id ?? HttpContext.TraceIdentifier });
        }
    }
}

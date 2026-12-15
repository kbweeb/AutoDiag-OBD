namespace AutoDiag.Models
{
    public class HomeViewModel
    {
        public List<VehicleSummaryDto> Vehicles { get; set; } = new();
        public string? BackendError { get; set; }
        public string BackendUrl { get; set; } = "";
    }

    public class DashboardViewModel
    {
        public string VehicleId { get; set; } = "";
        public string DisplayName { get; set; } = "";
        public int RefreshSeconds { get; set; } = 2;
        public int HistoryMinutes { get; set; } = 10;
    }
}

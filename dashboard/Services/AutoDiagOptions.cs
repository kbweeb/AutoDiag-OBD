namespace AutoDiag.Services
{
    /// <summary>Bound from the "AutoDiag" section of appsettings.json.</summary>
    public class AutoDiagOptions
    {
        public const string Section = "AutoDiag";

        public string BackendBaseUrl { get; set; } = "http://localhost:8081";
        public int RefreshSeconds { get; set; } = 2;
        public int HistoryMinutes { get; set; } = 10;
        /// <summary>How long to wait for a diagnosis before giving up.</summary>
        public int DiagnoseTimeoutSeconds { get; set; } = 45;
    }
}

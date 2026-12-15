using System.ComponentModel.DataAnnotations;

namespace AutoDiag.Models
{
    public class FleetViewModel
    {
        public List<VehicleSummaryDto> Vehicles { get; set; } = new();
        public string? BackendError { get; set; }
        public string BackendUrl { get; set; } = "";

        public int Count(string status) =>
            Vehicles.Count(v => string.Equals(v.Status, status, StringComparison.OrdinalIgnoreCase));
    }

    public class VehicleDetailsViewModel
    {
        public VehicleSummaryDto Vehicle { get; set; } = default!;
        public HealthReportDto? Health { get; set; }
        public TelemetryDto? Latest { get; set; }
        public string? BackendError { get; set; }
    }

    /// <summary>Edit form. Limits match the backend's VehicleUpdateRequest validation.</summary>
    public class VehicleEditModel
    {
        public string VehicleId { get; set; } = "";

        [StringLength(60, ErrorMessage = "Make can be at most 60 characters.")]
        public string? Make { get; set; }

        [StringLength(60, ErrorMessage = "Model can be at most 60 characters.")]
        public string? Model { get; set; }

        [Range(1980, 2100, ErrorMessage = "Year must be between 1980 and 2100.")]
        public int? Year { get; set; }
    }

    public class HistoryViewModel
    {
        public string VehicleId { get; set; } = "";
        public string DisplayName { get; set; } = "";
        public int Minutes { get; set; }
        public int Limit { get; set; }
        public List<TelemetryDto> Readings { get; set; } = new();
        public string? BackendError { get; set; }

        public static readonly int[] MinuteChoices = { 5, 10, 30, 60, 180, 720, 1440 };
    }

    public class DiagnoseViewModel
    {
        public string VehicleId { get; set; } = "";
        public string DisplayName { get; set; } = "";

        [StringLength(500, ErrorMessage = "Keep the description under 500 characters.")]
        [Display(Name = "What do you notice? (optional)")]
        public string? Question { get; set; }

        public DiagnosisDto? Result { get; set; }
        public string? Error { get; set; }
    }

    /// <summary>Repairs tab: past repairs plus the "record a repair" form.</summary>
    public class RepairsViewModel
    {
        public string VehicleId { get; set; } = "";
        public string DisplayName { get; set; } = "";
        public List<RepairDto> Repairs { get; set; } = new();
        public List<DiagnosisSummaryDto> Diagnoses { get; set; } = new();
        public List<CauseOptionDto> Causes { get; set; } = new();
        public bool CausesUnavailable { get; set; }
        public RepairFormModel Form { get; set; } = new();
        public string? BackendError { get; set; }

        public int Judged => Repairs.Count(r => r.ModelAgreed.HasValue);
        public int Agreed => Repairs.Count(r => r.ModelAgreed == true);

        public static readonly (string Value, string Label)[] Outcomes =
        {
            ("FIXED", "Fixed: the problem is gone"),
            ("PARTLY", "Partly fixed: some symptoms remain"),
            ("NOT_FIXED", "Not fixed: the problem is still there"),
        };
    }

    /// <summary>"What was actually wrong" form. Limits match the backend's RepairRequest validation.</summary>
    public class RepairFormModel : IValidatableObject
    {
        [Display(Name = "Which diagnosis is this about?")]
        public long? DiagnosisId { get; set; }

        [Required, DataType(DataType.Date), Display(Name = "Repair date")]
        public DateOnly RepairDate { get; set; } = DateOnly.FromDateTime(DateTime.Today);

        [Required(ErrorMessage = "Pick what was actually wrong.")]
        [Display(Name = "What was actually wrong?")]
        public string? ConfirmedCause { get; set; }

        [StringLength(200), Display(Name = "Describe the fault")]
        public string? OtherDescription { get; set; }

        [Required(ErrorMessage = "Say what was done.")]
        [StringLength(500), Display(Name = "What was done")]
        public string? WorkDone { get; set; }

        [Required, Display(Name = "Did it fix the problem?")]
        public string Outcome { get; set; } = "FIXED";

        [StringLength(1000), Display(Name = "Notes (optional)")]
        public string? Notes { get; set; }

        public IEnumerable<ValidationResult> Validate(ValidationContext context)
        {
            if (ConfirmedCause == "other" && string.IsNullOrWhiteSpace(OtherDescription))
                yield return new ValidationResult("Describe the fault.", new[] { nameof(OtherDescription) });
            if (RepairDate > DateOnly.FromDateTime(DateTime.Today))
                yield return new ValidationResult("The repair date can't be in the future.", new[] { nameof(RepairDate) });
        }
    }
}

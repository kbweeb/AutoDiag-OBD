using AutoDiag.Services;

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddControllersWithViews();

builder.Services.Configure<AutoDiagOptions>(builder.Configuration.GetSection(AutoDiagOptions.Section));
builder.Services.AddHttpClient<IBackendApiClient, BackendApiClient>((sp, http) =>
{
    var options = builder.Configuration.GetSection(AutoDiagOptions.Section).Get<AutoDiagOptions>() ?? new();
    http.BaseAddress = new Uri(options.BackendBaseUrl.TrimEnd('/') + "/");
    // Overall cap; diagnose calls use their own (longer) per-request timeout.
    http.Timeout = TimeSpan.FromSeconds(Math.Max(options.DiagnoseTimeoutSeconds + 5, 30));
});

var app = builder.Build();

if (!app.Environment.IsDevelopment())
{
    app.UseExceptionHandler("/Home/Error");
    app.UseHsts();
    app.UseHttpsRedirection();
}
// In Development we stay on plain HTTP so a phone on the same Wi-Fi can open http://<pc-ip>:5072
// without certificate warnings.

app.UseRouting();

app.UseAuthorization();

app.MapStaticAssets();

app.MapControllerRoute(
    name: "default",
    pattern: "{controller=Home}/{action=Index}/{id?}")
    .WithStaticAssets();

app.Run();

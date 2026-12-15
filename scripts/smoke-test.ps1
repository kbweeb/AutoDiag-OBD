# End-to-end check once all three services are running:
#   powershell -ExecutionPolicy Bypass -File scripts\smoke-test.ps1
# Posts one reading with an overheat + misfire, then reads it back through every layer.
$ErrorActionPreference = "Stop"
$vid = "SMOKE-TEST"
$now = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$reading = @{ vehicleId=$vid; timestamp=$now; rpm=950; speedKph=0; coolantTempC=110; engineLoadPct=30;
              throttlePositionPct=12; fuelLevelPct=8; dtcs=@("P0301") } | ConvertTo-Json

function Step($name, $block) {
    try { $r = & $block; Write-Host "[PASS] $name" -ForegroundColor Green; return $r }
    catch { Write-Host "[FAIL] $name - $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
}

Step "AI service is up"           { Invoke-RestMethod http://localhost:8000/health } | Out-Null
Step "Backend accepts telemetry"  { Invoke-RestMethod http://localhost:8081/api/v1/telemetry -Method Post -ContentType "application/json" -Body $reading } | Out-Null
$latest = Step "Backend returns latest" { Invoke-RestMethod "http://localhost:8081/api/v1/telemetry/$vid/latest" }
$health = Step "Health rules run"     { Invoke-RestMethod "http://localhost:8081/api/v1/vehicles/$vid/health" }
Write-Host "       status=$($health.status) score=$($health.score) alerts=$($health.alerts.Count)"
$diag = Step "Backend -> AI diagnosis" { Invoke-RestMethod "http://localhost:8081/api/v1/vehicles/$vid/diagnose" -Method Post -ContentType "application/json" -Body '{"question":"engine shaking"}' }
Write-Host "       severity=$($diag.severity) refs=$(($diag.references | ForEach-Object code) -join ',')"
Step "Dashboard live endpoint"   { Invoke-RestMethod "http://localhost:5072/dash/api/$vid/live" } | Out-Null
Step "Dashboard page renders"    { Invoke-WebRequest "http://localhost:5072/Dashboard/Index/$vid" -UseBasicParsing } | Out-Null
Write-Host "`nAll layers connected. Open http://localhost:5072/Dashboard/Index/$vid" -ForegroundColor Cyan

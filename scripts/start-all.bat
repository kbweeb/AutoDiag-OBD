@echo off
REM Opens backend, AI service and dashboard in separate windows.
REM Pass "h2" to run the backend without PostgreSQL:  start-all.bat h2
if /I not "%1"=="h2" call "%~dp0start-db.bat"
start "AutoDiag backend" cmd /k "%~dp0start-backend.bat" %1
start "AutoDiag AI" cmd /k "%~dp0start-ai.bat"
timeout /t 20 /nobreak >nul
start "AutoDiag dashboard" cmd /k "%~dp0start-dashboard.bat"
echo.
echo Backend:   http://localhost:8081/api/v1/vehicles
echo AI docs:   http://localhost:8000/docs
echo Dashboard: http://localhost:5072

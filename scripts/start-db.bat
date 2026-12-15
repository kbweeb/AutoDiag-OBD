@echo off
REM Starts AutoDiag's own PostgreSQL server on port 5434 (data in .\pgdata).
REM Login: postgres / postgres, database: autodiag. Separate from any other PostgreSQL on this PC.
REM Stop it with: "C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe" -D pgdata stop
cd /d "%~dp0.."
set "PGBIN=C:\Program Files\PostgreSQL\18\bin"
"%PGBIN%\pg_ctl.exe" -D pgdata status >nul 2>&1
if errorlevel 1 (
    "%PGBIN%\pg_ctl.exe" -D pgdata -l pgdata.log -o "-p 5434" -w start
) else (
    echo AutoDiag PostgreSQL is already running on port 5434.
)

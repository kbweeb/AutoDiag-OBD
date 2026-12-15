@echo off
REM ASP.NET Core dashboard on http://localhost:5072 — also reachable from a phone on the same Wi-Fi
REM at http://<this-PC's-IP>:5072  (run "ipconfig" to find the IPv4 address)
cd /d "%~dp0..\dashboard"
set ASPNETCORE_ENVIRONMENT=Development
dotnet run --launch-profile "phone (LAN)"

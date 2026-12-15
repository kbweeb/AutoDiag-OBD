@echo off
REM Spring Boot backend on http://localhost:8081  (needs JDK 21)
REM Usage: start-backend.bat        -> uses PostgreSQL (database "autodiag", user/pass postgres/postgres)
REM        start-backend.bat h2     -> no PostgreSQL needed, data kept in backend\data\
cd /d "%~dp0..\backend"
if /I "%1"=="h2" (
    call .\mvnw.cmd spring-boot:run -Dspring-boot.run.profiles=h2
) else (
    call .\mvnw.cmd spring-boot:run
)

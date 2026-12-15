# AutoDiag — System Architecture

AI-Powered On-Board Vehicle Health Analyzer. A small OBD-II reader sends live engine data over Wi-Fi.
The data is stored, checked against health rules, explained by an AI service, and shown on a phone-friendly web dashboard.

```
 ┌──────────── In the car ────────────┐        ┌──────────────────── Laptop / server ─────────────────────┐
 │                                    │        │                                                            │
 │  Vehicle ECU ──OBD-II──► ELM327 ───┼─UART/──┤                                                            │
 │                          adapter   │  BT    │                                                            │
 │                            │       │        │                                                            │
 │                         ESP32 ─────┼─Wi-Fi──┼─► Spring Boot backend :8081 ───► PostgreSQL (or H2)        │
 │            (vehicle-simulator/     │ HTTP   │     • ingest + validate          telemetry history          │
 │             simulator.py stands    │ POST   │     • health rule engine                                    │
 │             in for this for now)   │ JSON   │     • REST API ───────────► FastAPI AI service :8000         │
 └────────────────────────────────────┘        │            ▲                   • DTC/symptom knowledge base   │
                                               │            │                   • trained diagnosis models    │
                                               │            │                   • incident (crash...) analysis│
                                               │   ASP.NET Core dashboard :5072                               │
                                               │     • server-side proxy to backend                           │
                                               └────────────▲─────────────────────────────────────────────────┘
                                                            │ HTTP (same Wi-Fi / hotspot)
                                                    Phone or laptop browser
```

## Components

| Layer | Tech | Folder | Responsibility |
|---|---|---|---|
| Edge device | ESP32 + ELM327 | *(firmware, later)* | Poll OBD-II PIDs + DTCs, POST JSON every 1–3 s |
| Simulator | Python | `vehicle-simulator/` | Stands in for the ESP32 during development |
| Backend | Java 21, Spring Boot 4, JPA | `backend/` | Ingest, store, rule-based health, REST API, calls AI |
| Database | PostgreSQL (H2 fallback) | — | `vehicles`, `telemetry`, `telemetry_dtcs` |
| AI service | Python, FastAPI, scikit-learn, NumPy | `ai-service/` | Trained root-cause, onset and prognosis models, incident analysis, DTC knowledge base |
| Dashboard | C# ASP.NET Core MVC (.NET 10) | `dashboard/` | Live gauges, trend, alerts, "Diagnose my car" |

## Backend layering (N-layered)

`backend/src/main/java/com/autodiag/backend/`
```
controller/   TelemetryController, VehicleController        HTTP only, no logic
service/      TelemetryService, HealthService,              business rules
              VehicleService, DiagnosisService
client/       AiServiceClient                               outbound HTTP to the AI service
repository/   TelemetryRepository, VehicleRepository        Spring Data JPA
model/        Vehicle, Telemetry                            JPA entities
dto/          TelemetryRequest, HealthReport, ...           API contracts (records)
config/       WebConfig, HealthThresholds, AiServiceProperties
exception/    GlobalExceptionHandler, NotFound..., AiServiceUnavailable...
```

The dashboard (`dashboard/`) has the same layering: `Controllers` → `Services/BackendApiClient` (typed HttpClient) → `Models` (DTO records mirroring the Java DTOs) → `Views`.

## Data flow

1. **Ingest:** the ESP32 or simulator sends `POST /api/v1/telemetry`. The backend validates the reading and registers the vehicle automatically the first time it reports. The reading is then stored.
2. **Live view:** the phone requests `GET /dash/api/{id}/live` every 2 s. The dashboard server calls the backend's `latest` and `health` endpoints in parallel and returns one combined response.
3. **Health rules:** `HealthService` compares the latest reading with thresholds (coolant, RPM, fuel, idle) and collects fault codes from the last 10 minutes. It produces OK, WARNING, CRITICAL or OFFLINE and a 0–100 score. This check is cheap, so it runs on every refresh.
4. **Diagnosis (on demand):** the driver presses *Diagnose*. The request goes from the dashboard to `POST /api/v1/vehicles/{id}/diagnose` on the backend, which calls `POST /diagnose` on the AI service. The AI service builds its answer in three steps:
   - exact lookup of each fault code
   - symptom entries for each rule alert
   - semantic search (in-memory NumPy cosine similarity) on the driver's question and on unusual readings
   - the trained model (`app/ml/`): root cause, how far it has developed, when it started, days until critical, and 30-day risks
   - the incident analysis: what the driver says happened (crash, pothole, flood...) checked against the data from before and after it

   `app/explain.py` then writes the summary from those findings. None of these steps can lower a CRITICAL rating.

## REST API (backend, port 8081)

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/telemetry` | Ingest one reading (ESP32/simulator) |
| GET | `/api/v1/telemetry/{id}/latest` | Newest reading |
| GET | `/api/v1/telemetry/{id}/history?minutes=10&limit=300` | Readings for charts, oldest first |
| GET | `/api/v1/vehicles` | All vehicles + status |
| GET/PUT | `/api/v1/vehicles/{id}` | Read / set make, model, year |
| GET | `/api/v1/vehicles/{id}/health` | Rule-engine report |
| POST | `/api/v1/vehicles/{id}/diagnose` | AI diagnosis, body `{"question": "..."}` optional |

Telemetry JSON (unchanged from the existing contract):
```json
{"vehicleId":"TOYOTA-001","timestamp":"2026-11-21T04:47:03Z","rpm":850,"speedKph":0,
 "coolantTempC":88,"engineLoadPct":20,"throttlePositionPct":12,"fuelLevelPct":64,"dtcs":["P0301"]}
```

## AI service API (port 8000)
`GET /health`, `GET /dtc/{code}`, `GET /search?q=...`, `POST /diagnose`. Interactive docs are at `/docs`.

## Design decisions
- **The phone talks only to the dashboard.** The browser never needs the backend's address, there are no CORS problems, and the dashboard can later be hosted separately.
- **Fast rules first, AI on demand.** The health rules are deterministic and fast enough to run every 2 s. The AI call is slower, so it runs only when the driver asks.
- **Runs offline and on a laptop CPU.** All models are trained here and run in-process: no external AI service, no vector database, no GPU. The default embedder uses hashing, so no model download is needed (`AUTODIAG_EMBEDDER=fastembed` gives better semantic search). See *Efficiency* in the README for measurements.
- **H2 profile** for running the backend without PostgreSQL installed.

## Not built yet
- ESP32 firmware: Wi-Fi config, ELM327 AT commands, PID polling loop, offline buffering
- Authentication and per-user vehicles
- Push alerts (e.g. SignalR or WebSocket instead of polling)
- Larger DTC knowledge base, including manufacturer-specific codes

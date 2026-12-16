# AutoDiag — AI-Powered On-Board Vehicle Health Analyzer

Live OBD-II data from the car, sent over Wi-Fi to a backend, checked for problems, explained by an AI service, and shown on your phone.
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full design.

| Service | Port | Folder |
|---|---|---|
| Spring Boot backend (Java 21) | 8081 | `backend/` |
| AI diagnosis service (FastAPI + own trained models) | 8000 | `ai-service/` |
| Dashboard web app (ASP.NET Core, .NET 10) | 5072 | `dashboard/` |
| Vehicle simulator (stands in for the ESP32) | — | `vehicle-simulator/` |

## Project layout
```
AutoDiag/
├── backend/            Spring Boot API  (pom.xml, mvnw.cmd, src/main/java/com/autodiag/backend/...)
├── dashboard/          ASP.NET Core MVC (AutoDiag.csproj, Controllers/, Services/, Models/, Views/, wwwroot/)
├── ai-service/         FastAPI + trained models (app/, app/ml/, data/, models/, tests/)
├── vehicle-simulator/  Python stand-in for the ESP32
├── scripts/            start-*.bat, smoke-test.ps1
├── docs/               ARCHITECTURE.md
├── venv/               shared Python virtual environment (simulator + AI service)
└── AutoDiag.slnx       Visual Studio solution -> dashboard/AutoDiag.csproj
```
Open `backend/` in IntelliJ, `AutoDiag.slnx` in Visual Studio, and `ai-service/` in PyCharm or VS Code.

## Prerequisites
- JDK 21. Maven isn't needed; `backend\mvnw.cmd` downloads it.
- Python 3.11+
- .NET 10 SDK, already present if Visual Studio built this project before
- PostgreSQL 18 installed. `scripts\start-db.bat` runs AutoDiag's own server on port 5434 (data in `pgdata\`, database `autodiag`, login `postgres`/`postgres`) and `start-all.bat` calls it for you. **Or** skip PostgreSQL and use the `h2` option below

## Run it (Windows)
```bat
scripts\start-all.bat          :: with PostgreSQL
scripts\start-all.bat h2       :: without PostgreSQL (file database in backend\data\)
```
Or start each service in its own terminal:
```bat
scripts\start-backend.bat [h2]
scripts\start-ai.bat           :: first run installs ai-service\requirements.txt into .\venv
scripts\start-dashboard.bat
```
Then feed it data with the simulator (`venv\Scripts\python vehicle-simulator\simulator.py`) and open **http://localhost:5072**.
With a single vehicle, the home page opens its dashboard straight away.

### Open it on your phone
1. Connect the phone to the same Wi-Fi or hotspot as the PC.
2. Run `ipconfig` and note the PC's IPv4 address, e.g. `192.168.1.23`.
3. On the phone, open `http://192.168.1.23:5072`.
4. If the page doesn't load, allow port 5072 through Windows Firewall (run in an admin terminal):
   `netsh advfirewall firewall add rule name="AutoDiag dashboard" dir=in action=allow protocol=TCP localport=5072`

## Check everything is wired together
With all three services running:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\smoke-test.ps1
```
This posts an overheating and misfiring reading, then reads it back through the backend, health rules, AI diagnosis and dashboard. Each step prints PASS or FAIL.

## Trained diagnosis model
The AI service runs a trained model (`ai-service/app/ml/`) next to the knowledge base. It reads the latest readings,
up to 60 days of per-day summaries and the fault-code history, which the backend aggregates from the telemetry
table. It returns:
- **Root cause** with a confidence score and the next most likely alternatives (22 faults + healthy, see `app/ml/catalog.py`)
- **How it happened:** the mechanism, plus the evidence in this car's own data
- **When it started:** an estimated onset date, and the first related fault code
- **How to proceed:** ordered actions
- **Prognosis:** days until the fault becomes critical, the 30-day risk of each outcome (overheating, engine damage,
  catalytic converter, breakdown, …) and trend forecasts. The risks are computed from the predicted cause and
  progress with the same hazard model that generates the training labels (`app/ml/prognosis.py`); on held-out cars
  this was more accurate than eight separately trained risk models and needs no extra models.

It appears as `analysis` in the `/diagnose` response and as the *Root cause* and *What happens next* cards on the
Diagnose page.

```bat
cd ai-service
..\venv\Scripts\python -m app.ml.train                    :: one run, a few minutes
..\venv\Scripts\python -m app.ml.overnight --until 07:00  :: keep improving until a deadline
```
The overnight run keeps simulating more cars and trying classifier settings. A setting is kept only if it beats
the best validation accuracy **and** predicts one car within 20 ms on a single CPU thread. Validation cars (used
for choosing) and test cars (used only for reporting) come from separate simulator seeds. Each improvement is
saved atomically, and the running AI service reloads it on its next request, without a restart. Progress is in
`ai-service/models/overnight/progress.md`. Held-out results are in `ai-service/models/metrics.json` and at
`GET http://localhost:8000/model`.

### Efficiency
Everything runs locally on the CPU, with no external AI services or vector database. Measure it with
`..\venv\Scripts\python benchmark.py` in `ai-service/`. That runs 200 realistic diagnoses (60 days of history plus a
driver's account) and writes `models/benchmark.json`.

| | Before | After |
|---|---|---|
| Python import time | 8.5 s | 1.3 s |
| Memory (service + models) | 292 MB | 213 MB |
| Trained models per diagnosis | 12 | 4 (risk is computed) |
| Dependencies | + Claude SDK, Qdrant, gRPC | removed |

**Limitation:** there is no labelled dataset of real repairs yet, so the model learns from a simulator
(`app/ml/simulator.py`). The simulator encodes how each fault changes the readings and sets codes, with deliberate noise:
cleared codes, faults that have not set a code yet, stray codes and old repaired faults. Accuracy figures are measured
on simulated cars. Real-world accuracy will be lower until the model is retrained on real, confirmed repairs.

### Telling it what happened (crashes, potholes, floods...)
Whatever the driver types in "What do you notice?" is read by a text model (`app/ml/incident_text.py`). It
recognises events such as a collision, a hard hit underneath (pothole, kerb, gutter), deep water, overheating,
wrong or bad fuel, running out of fuel, a flat battery or jump start, a long time parked, or a recent repair. It also
picks out where the car was hit, how badly, and when ("yesterday", "3 days ago", "on Monday").

[`app/ml/incidents.py`](ai-service/app/ml/incidents.py) lists the parts each event puts at risk; for collisions
this depends on which side was hit. For each part, the readings and fault codes from before and after the incident
date are compared. Every part on the Diagnose page then gets one of four labels:
- **Data shows damage:** e.g. "coolant at idle went from 91 °C before the crash to 108 °C after it"
- **Was like this before:** the problem predates the event, so the event didn't cause it
- **No sign yet:** checked, nothing changed
- **Check by eye:** the OBD port can't see it, e.g. the A/C condenser or the suspension

Retrain the text model (a few seconds) after adding phrasings:
```bat
cd ai-service
..\venv\Scripts\python -m app.ml.incident_text
```
It reports accuracy on two sets of hand-written sentences it never trains on: `data/incident_eval.json` and
`data/incident_eval_fresh.json`.

The written explanation comes from `app/explain.py`. It takes what the incident analysis, the trained model
and the knowledge base found, and writes it in a mechanic's order: what is wrong, how it happened, what the
data shows, when it started, what happens next, and how urgent it is. Every sentence comes from a finding, so
nothing is made up, and it needs no internet.

### Teaching it with real repairs
Every diagnosis is stored with the exact data the model saw. After a mechanic fixes the car, open the vehicle's
**Repairs** tab (or click *Record the repair* under a diagnosis) and record what was actually wrong, what was done,
and whether it fixed the problem. The tab also shows how often the AI was right for that car.

If a repair has no diagnosis to link to, the backend saves a snapshot of the car's data from before the repair day.
To retrain with the confirmed repairs (only *Fixed* repairs with a known cause are used):
```bat
cd ai-service
..\venv\Scripts\python -m app.ml.train --cases http://localhost:8081/api/v1/training/cases
```
The run first scores the simulator-only model on the real repairs. That is the honest real-world accuracy figure,
reported as `realRepairs.simulatorOnlyAccuracy` in `metrics.json`. The real repairs are then added to training,
each counting 20× a simulated car (`--real-weight`). Restart the AI service to load the new model.

| Endpoint | |
|---|---|
| `POST /api/v1/vehicles/{id}/repairs` | record a repair (`diagnosisId` optional; otherwise it is linked to the latest diagnosis in the 30 days before) |
| `GET /api/v1/vehicles/{id}/repairs`, `.../diagnoses` | repair history; past diagnoses |
| `GET /api/v1/repairs/causes` | the faults the model knows (proxied from the AI service's `/causes`) |
| `GET /api/v1/training/cases` | training export (`?includeUnfixed=true` for all outcomes) |
| `GET /api/v1/training/stats` | repairs collected and how often the AI agreed |

## RAG with fine-tuned models
On top of the knowledge base and the trained diagnosis model, the AI service does retrieval-augmented generation with
two small models fine-tuned on the project's own data. Both run with onnxruntime on the CPU, with no PyTorch and no
outside AI services.

| | Base model | Fine-tuned on | Deployed size |
|---|---|---|---|
| Retriever (`app/rag/retriever.py`) | all-MiniLM-L6-v2 (22M) | 1,805 question → passage pairs | 23 MB int8 ONNX |
| Writer (`app/rag/writer.py`) | SmolLM2-135M-Instruct | 4,000 simulated diagnoses → explanations | 137 MB int8 ONNX |

- **Passages** (`app/rag/corpus.py`): the 41 fault-code/symptom entries, the 22 root causes and the parts an incident can damage, 106 in all.
- **Retriever:** on 432 held-out questions, recall@1 rose from 0.26 (old hashing search) to 0.79, and recall@3 to 0.92. A query takes about 6 ms. Results are in `models/retriever/metrics.json`.
- **Writer:** reads the findings plus the three retrieved passages and writes the explanation. It runs in the background:
  `/diagnose` answers at once with the rule-based explanation and a `writeupId`, and the dashboard polls
  `GET /api/v1/writeups/{id}` until the write-up is ready. A **grounding check** rejects any write-up that mentions a number or
  fault code that is not in the findings, and the rule-based explanation then stands. On held-out cars about 85% pass, at about 7 s each on
  one laptop CPU thread. On Render's free plan (0.1 CPU), expect 1–3 minutes.

Retrain both (needs an NVIDIA GPU; about 20 minutes):
```bat
cd ai-service
py -3.12 -m venv training\.venv
training\.venv\Scripts\pip install torch --index-url https://download.pytorch.org/whl/cu124
training\.venv\Scripts\pip install transformers sentence-transformers datasets accelerate "optimum[onnxruntime]" onnx pytest scikit-learn==1.9.1
training\.venv\Scripts\python -m training.make_data --cars 4000
training\.venv\Scripts\python -m training.train_retriever
training\.venv\Scripts\python -m training.train_writer
```
The writer model is committed as `models/writer/model.onnx.part*` (GitHub's 100 MB file limit). The service and the
Docker build join the parts.

## Live on Render (free plan)
`render.yaml` is a Render Blueprint for five free resources: dashboard, backend, AI service, answer writer (it needs a
512 MB instance to itself) and PostgreSQL. Free services sleep after 15 minutes without traffic, so the first visit after
that takes a minute or two. Render deletes free databases after 30 days.

Live dashboard: https://autodiag-dashboard-y3kg.onrender.com. A vehicle appears once something posts telemetry to it,
so point the simulator at the live backend:

```
venv\Scripts\python vehicle-simulator\simulator.py https://autodiag-backend-y3kg.onrender.com
```

## Tests
```bat
cd backend && mvnw.cmd test -Dtest=HealthServiceTest     :: rule engine (no database needed)
cd ai-service && ..\venv\Scripts\python -m pytest
```
The existing `AutoDiagBackendApplicationTests` loads the full Spring context, so PostgreSQL must be running for it.

## Configuration
- **Backend:** `backend/src/main/resources/application.properties`
  - `autodiag.ai.base-url`
  - health thresholds `autodiag.health.*`
  - database settings. The `h2` profile is in `application-h2.properties`.
- **Dashboard:** `dashboard/appsettings.json` → `AutoDiag:BackendBaseUrl`, `RefreshSeconds`, `HistoryMinutes`
- **AI service:** environment variables
  - `AUTODIAG_MODEL_FILE` points at a different trained model file.
  - `AUTODIAG_EMBEDDER=fastembed` gives better search; it needs `pip install fastembed`.
- **Knowledge base:** `ai-service/data/dtc_knowledge.json`. Add entries there; it is indexed (an in-memory NumPy matrix) every time the service starts.

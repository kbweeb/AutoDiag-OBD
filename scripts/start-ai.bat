@echo off
REM FastAPI AI diagnosis service on http://localhost:8000  (docs at /docs)
REM Uses the project venv; installs requirements the first time (and again when they change).
cd /d "%~dp0.."
if not exist venv\Scripts\python.exe (
    echo Creating virtual environment...
    py -3 -m venv venv || python -m venv venv
)
if not exist venv\.ai-installed-3 (
    venv\Scripts\python.exe -m pip install -r ai-service\requirements.txt && echo ok> venv\.ai-installed-3
)
cd ai-service
if not exist models\diagnosis_model.joblib (
    echo No trained diagnosis model found - answers will come from the knowledge base only.
    echo Train it with:  ..\venv\Scripts\python -m app.ml.train
)
..\venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000

"""Trained-model tests. Skipped when models/diagnosis_model.joblib has not been trained yet."""
from datetime import date, datetime, time, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.ml import simulator
from app.ml.features import FIELDS, extract
from app.ml.predictor import Predictor
from app.schemas import DiagnoseRequest

needs_model = pytest.mark.skipif(not config.MODEL_FILE.exists(), reason="model not trained")
TODAY = date(2026, 11, 27)
INT_FIELDS = {"samples", "idleSamples", "lowIdleSamples", "cruiseSamples", "movingStallSamples",
              "implausibleCoolantSamples", "speedDropoutSamples"}


def to_request(history, vehicle_id="SIM-1") -> dict:
    """Simulated car -> the JSON the Spring backend sends."""
    daily = []
    for row, ago in zip(history.table, history.days_ago):
        d = {"day": (TODAY - timedelta(days=int(ago))).isoformat()}
        for f, v in zip(FIELDS, row):
            if not np.isnan(v):
                d[f] = int(v) if f in INT_FIELDS else float(v)
        d["dtcCounts"] = {c: 5 for c, days in history.dtc_days.items() if ago in days}
        daily.append(d)
    ts = datetime.combine(TODAY, time(12, 0), tzinfo=timezone.utc).isoformat()
    return {
        "vehicleId": vehicle_id,
        "vehicleYear": None if np.isnan(history.age_years) else TODAY.year - int(round(history.age_years)),
        "telemetry": {"vehicleId": vehicle_id, "timestamp": ts, "rpm": 800, "speedKph": 0,
                      "coolantTempC": 90, "engineLoadPct": 22, "throttlePositionPct": 13,
                      "fuelLevelPct": 50, "dtcs": sorted(history.active_now)},
        "dtcs": sorted(history.active_now),
        "dailyHistory": daily,
    }


def test_backend_payload_gives_same_features_as_training():
    rng = np.random.default_rng(3)
    for cause in ("ignition_coil_failure", "radiator_fan_failure", "healthy", "vss_fault"):
        h, _ = simulator.simulate(rng, cause)
        h.age_years = float(round(h.age_years)) if not np.isnan(h.age_years) else h.age_years
        req = DiagnoseRequest(**to_request(h))
        rebuilt, _ = Predictor.build_history(req)
        np.testing.assert_allclose(extract(rebuilt), extract(h), rtol=1e-5, equal_nan=True)


def _simulated(cause, seed, min_severity=0.5):
    rng = np.random.default_rng(seed)
    while True:
        h, lab = simulator.simulate(rng, cause)
        if (cause == "healthy" or lab["severity"] >= min_severity) and len(h.days_ago) > 20:
            return h, lab


@needs_model
def test_root_cause_onset_and_prognosis_for_failing_coil():
    h, lab = _simulated("ignition_coil_failure", 11)
    with TestClient(app) as c:
        r = c.post("/diagnose", json=to_request(h)).json()
    a = r["analysis"]
    assert a["rootCause"]["id"] == "ignition_coil_failure"
    assert a["rootCause"]["mechanism"] and a["rootCause"]["evidence"]
    assert a["onset"]["estimatedDate"] is not None
    assert {x["system"] for x in a["prognosis"]["risks"]} & {"ignition", "catalytic_converter"}
    assert r["source"].startswith("model") or "model" in r["source"]
    assert r["likelyCauses"][0].startswith("Ignition coil")


@needs_model
def test_overheat_at_idle_points_to_fan():
    h, _ = _simulated("radiator_fan_failure", 5, 0.7)
    with TestClient(app) as c:
        a = c.post("/diagnose", json=to_request(h)).json()["analysis"]
    assert a["rootCause"]["id"] == "radiator_fan_failure"
    assert a["severity"] in ("HIGH", "CRITICAL")


@needs_model
def test_healthy_car_stays_ok():
    rng = np.random.default_rng(2)
    clean = stray = None
    while clean is None or stray is None:
        h, _ = simulator.simulate(rng, "healthy")
        if len(h.days_ago) > 20 and not h.dtc_days:
            clean = clean or h
        elif len(h.days_ago) > 20 and len(h.dtc_days) == 1 and not h.active_now:
            stray = stray or h
    with TestClient(app) as c:
        r = c.post("/diagnose", json=to_request(clean)).json()
        assert r["analysis"]["rootCause"]["id"] == "healthy"
        assert r["severity"] == "OK"
        # one old code that is no longer active may be flagged, but never as urgent
        r = c.post("/diagnose", json=to_request(stray)).json()
        assert r["analysis"]["severity"] in ("OK", "LOW", "MEDIUM")


@needs_model
def test_model_info_endpoint():
    with TestClient(app) as c:
        info = c.get("/model").json()
        assert info["metrics"]["rootCause"]["accuracy"] > 0.8
        assert c.get("/health").json()["model"] == info["version"]


def test_causes_endpoint_lists_catalogue():
    with TestClient(app) as c:
        causes = c.get("/causes").json()
    ids = [x["id"] for x in causes]
    assert "healthy" in ids and "radiator_fan_failure" in ids
    assert all(x["title"] for x in causes)


def test_real_repairs_load_as_training_examples(tmp_path):
    """The backend's /training/cases export turns into the same features the model was trained on."""
    import json
    from app.ml.catalog import CAUSE_IDS
    from app.ml.train import load_real_cases

    rng = np.random.default_rng(9)
    h, _ = simulator.simulate(rng, "vacuum_leak")
    cases = [
        {"repairId": 1, "confirmedCause": "vacuum_leak", "outcome": "FIXED", "payload": to_request(h)},
        {"repairId": 2, "confirmedCause": "flux_capacitor", "outcome": "FIXED", "payload": to_request(h)},
        {"repairId": 3, "confirmedCause": "evap_leak", "outcome": "FIXED", "payload": None},
    ]
    f = tmp_path / "cases.json"
    f.write_text(json.dumps(cases), encoding="utf-8")
    X, y, info = load_real_cases(str(f))
    assert X.shape == (1, len(extract(h)))
    assert [CAUSE_IDS[i] for i in y] == ["vacuum_leak"]
    assert info["skipped"] == {"cause not in catalogue": 1, "no recorded data": 1}

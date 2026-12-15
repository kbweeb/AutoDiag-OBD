"""The driver's account of what happened (crash, pothole, flood...) checked against the data."""
from datetime import date

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.ml import incident_text, simulator
from app.ml.features import FI
from tests.test_model import TODAY, to_request

needs_text_model = pytest.mark.skipif(not incident_text.MODEL_FILE.exists(), reason="incident model not trained")


@needs_text_model
@pytest.mark.parametrize("path", [incident_text.EVAL_FILE, incident_text.FRESH_EVAL_FILE])
def test_text_model_understands_unseen_sentences(path):
    report = incident_text.evaluate(incident_text.load_model(), path)
    assert report["accuracy"] >= 0.85, report["wrong"]


@needs_text_model
@pytest.mark.parametrize("text,zone,severity,days", [
    ("A taxi hit me from behind yesterday", "rear", None, 1),
    ("I crashed into a wall at 80 km/h two days ago", "front", "severe", 2),
    ("someone scraped my passenger side last week, just a small one", "right", "minor", 7),
    ("we rolled over on the highway this morning", "rollover", "severe", 0),
    ("I jammed a trotro", "front", None, None),
])
def test_crash_details(text, zone, severity, days):
    it = incident_text.understand(text, TODAY)
    assert it is not None and it.type == "collision"
    assert (it.zone, it.severity, it.days_ago) == (zone, severity, days)


@needs_text_model
def test_symptoms_alone_are_not_an_incident():
    assert incident_text.understand("my car shakes at idle and the engine light is on", TODAY) is None


def _healthy_car(seed=4):
    rng = np.random.default_rng(seed)
    while True:
        h, _ = simulator.simulate(rng, "healthy")
        if len(h.days_ago) > 30 and not h.dtc_days:
            return h


def _overheating_since(h, days):
    """Coolant runs ~13 °C hotter from `days` ago onwards, as it would with a holed radiator."""
    after = h.days_ago <= days
    for f, bump in (("coolantAvg", 13), ("coolantMax", 15), ("idleCoolantAvg", 15), ("cruiseCoolantAvg", 12)):
        old = h.table[after, FI[f]].copy()
        h.table[after, FI[f]] = old + bump
        if f == "coolantAvg":
            var = h.table[after, FI["coolantSqAvg"]] - old ** 2
            h.table[after, FI["coolantSqAvg"]] = (old + bump) ** 2 + var
    h.recent = h.table[int(np.argmin(h.days_ago))].copy()
    return h


@needs_text_model
def test_front_crash_with_coolant_rising_after_it_blames_the_radiator():
    h = _overheating_since(_healthy_car(), 3)
    req = to_request(h)
    req["question"] = "a trotro crashed into the front of my car 3 days ago"
    with TestClient(app) as c:
        r = c.post("/diagnose", json=req).json()
    inc = r["incident"]
    assert inc["type"] == "collision" and inc["zone"] == "front" and inc["daysAgo"] == 3
    radiator = next(p for p in inc["parts"] if p["id"] == "radiator")
    assert radiator["status"] == "likely_damaged"
    assert any("before the crash" in e for e in radiator["evidence"])
    assert inc["parts"][0]["status"] == "likely_damaged"
    assert r["severity"] in ("HIGH", "CRITICAL")
    assert r["summary"].startswith("You described a front-end collision")
    assert r["likelyCauses"][0].startswith("Radiator")


@needs_text_model
def test_rear_crash_does_not_blame_front_parts():
    h = _healthy_car()
    req = to_request(h)
    req["question"] = "someone rear-ended me yesterday"
    with TestClient(app) as c:
        inc = c.post("/diagnose", json=req).json()["incident"]
    ids = [p["id"] for p in inc["parts"]]
    assert "radiator" not in ids and "exhaust" in ids
    assert not any(p["status"] == "likely_damaged" for p in inc["parts"])
    assert "nothing in the readings has changed" in inc["summary"]


@needs_text_model
def test_pothole_then_oil_pressure_code_is_urgent():
    h = _healthy_car(7)
    h.dtc_days["P0524"] = np.array([0.0, 1.0])
    h.active_now = {"P0524"}
    req = to_request(h)
    req["question"] = "I hit a big pothole two days ago"
    with TestClient(app) as c:
        inc = c.post("/diagnose", json=req).json()["incident"]
    oil = next(p for p in inc["parts"] if p["id"] == "oil_pan")
    assert inc["type"] == "underbody_strike"
    assert oil["status"] == "likely_damaged" and oil["critical"]
    assert inc["severity"] == "HIGH"


@needs_text_model
def test_problem_that_was_there_before_the_crash_is_not_blamed_on_it():
    h = _overheating_since(_healthy_car(), 30)   # running hot for a month, crash 2 days ago
    req = to_request(h)
    req["question"] = "someone hit the front of my car two days ago"
    with TestClient(app) as c:
        inc = c.post("/diagnose", json=req).json()["incident"]
    radiator = next(p for p in inc["parts"] if p["id"] == "radiator")
    assert radiator["status"] == "pre_existing"
    assert "already" in radiator["evidence"][0]
    assert "did not cause it" in inc["summary"]

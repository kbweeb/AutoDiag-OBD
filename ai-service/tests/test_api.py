from fastapi.testclient import TestClient

from app.main import app


def client():
    return TestClient(app)


def test_health_and_lookup():
    with client() as c:
        assert c.get("/health").json()["status"] == "UP"
        assert c.get("/dtc/p0301").json()["title"] == "Cylinder 1 misfire detected"
        assert c.get("/dtc/P1234").status_code == 404


def test_misfire_is_critical():
    with client() as c:
        r = c.post("/diagnose", json={
            "vehicleId": "TOYOTA-001",
            "telemetry": {"rpm": 900, "speedKph": 0, "coolantTempC": 88, "engineLoadPct": 25,
                          "throttlePositionPct": 10, "fuelLevelPct": 60, "dtcs": ["P0301"]},
            "dtcs": ["P0301"],
            "alerts": [{"code": "DTC_P0301", "severity": "CRITICAL", "metric": "dtc",
                        "message": "Fault code P0301 reported by the ECU."}],
        }).json()
        assert r["severity"] == "CRITICAL"
        assert r["references"][0]["code"] == "P0301"
        assert any("spark plug" in c.lower() for c in r["likelyCauses"])


def test_overheat_from_readings_only():
    with client() as c:
        r = c.post("/diagnose", json={
            "vehicleId": "X",
            "telemetry": {"rpm": 1500, "speedKph": 30, "coolantTempC": 110, "engineLoadPct": 40,
                          "throttlePositionPct": 20, "fuelLevelPct": 50},
            "alerts": [{"code": "COOLANT_CRITICAL", "severity": "CRITICAL", "message": "Engine is overheating."}],
        }).json()
        assert r["severity"] == "CRITICAL"
        assert r["references"][0]["code"] == "SYM-OVERHEAT"


def test_healthy_car_and_question_search():
    with client() as c:
        r = c.post("/diagnose", json={"vehicleId": "X", "telemetry": {"rpm": 800, "coolantTempC": 90,
                                                                       "fuelLevelPct": 70}}).json()
        assert r["severity"] == "OK"
        hits = c.get("/search", params={"q": "car smells like fuel after refuelling, fuel cap"}).json()
        assert {h["code"] for h in hits} & {"P0455", "P0442"}

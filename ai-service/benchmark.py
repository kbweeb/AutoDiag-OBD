"""
Efficiency benchmark for the AI service: startup time, model sizes, memory and diagnosis latency.

    cd ai-service
    ..\\venv\\Scripts\\python benchmark.py            # prints a table and writes models/benchmark.json

Each request is a realistic one: 60 days of daily history + today's readings + a driver's account.
"""
import json
import os
import statistics
import sys
import time
from pathlib import Path

t0 = time.perf_counter()
import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.ml import simulator  # noqa: E402
from tests.test_model import to_request  # noqa: E402

import_s = time.perf_counter() - t0
MODELS = Path(__file__).parent / "models"


def rss_mb() -> float | None:
    try:
        import psutil
        return psutil.Process(os.getpid()).memory_info().rss / 1e6
    except ImportError:
        return None


def main(n: int = 200):
    rng = np.random.default_rng(1)
    requests = []
    causes = ["healthy", "radiator_fan_failure", "ignition_coil_failure", "vacuum_leak", "coolant_leak"]
    for i in range(n):
        h, _ = simulator.simulate(rng, causes[i % len(causes)])
        req = to_request(h)
        if i % 2:
            req["question"] = "a taxi hit the front of my car two days ago"
        requests.append(req)

    t1 = time.perf_counter()
    with TestClient(app) as c:
        startup_s = time.perf_counter() - t1
        c.post("/diagnose", json=requests[0])  # warm-up
        times = []
        for req in requests:
            s = time.perf_counter()
            r = c.post("/diagnose", json=req)
            times.append((time.perf_counter() - s) * 1000)
            assert r.status_code == 200, r.text
        mem = rss_mb()

    times.sort()
    result = {
        "python": sys.version.split()[0],
        "importSeconds": round(import_s, 2),
        "startupSeconds": round(startup_s, 2),
        "requests": n,
        "latencyMs": {"p50": round(statistics.median(times), 1),
                      "p95": round(times[int(0.95 * len(times)) - 1], 1),
                      "max": round(times[-1], 1)},
        "throughputPerSecond": round(1000 / statistics.mean(times), 1),
        "memoryMB": round(mem, 1) if mem else "install psutil to measure",
        "modelFilesMB": {f.name: round(f.stat().st_size / 1e6, 2) for f in sorted(MODELS.glob("*.joblib"))},
    }
    print(json.dumps(result, indent=2))
    (MODELS / "benchmark.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

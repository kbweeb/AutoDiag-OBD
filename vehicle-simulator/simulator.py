import os
import random
import sys
import time
from datetime import datetime, timezone

import requests

# Local backend by default. To feed the live Render backend instead:
#   python simulator.py https://autodiag-backend-y3kg.onrender.com
BACKEND = (sys.argv[1] if len(sys.argv) > 1
           else os.environ.get("AUTODIAG_BACKEND_URL", "http://localhost:8081"))
API_URL = BACKEND.rstrip("/") + "/api/v1/telemetry"

VEHICLE_ID = "TOYOTA-001"

# Initial simulated engine readings
rpm = 850.0
speed = 0.0
coolant = 75.0
engine_load = 15.0
throttle = 10.0
fuel = 80.0

def generate_telemetry():

    global rpm, speed, coolant
    global engine_load, throttle, fuel

    # Simulate changing engine RPM
    rpm += random.uniform(-250, 350)
    rpm = max(700, min(rpm, 4500))

    # Simulate vehicle speed
    speed += random.uniform(-5, 8)
    speed = max(0, min(speed, 120))

    # Simulate engine temperature
    coolant += random.uniform(-0.3, 0.6)
    coolant = max(70, min(coolant, 110))

    # Simulate engine load
    engine_load = random.uniform(15, 85)

    # Simulate throttle position
    throttle = random.uniform(5, 70)

    # Simulate gradual fuel consumption
    fuel = max(0, fuel - random.uniform(0, 0.03))

    # Occasionally simulate a diagnostic fault
    dtcs = ["P0301"] if random.random() < 0.10 else []

    return {
        "vehicleId": VEHICLE_ID,
        "timestamp": datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ),
        "rpm": round(rpm, 2),
        "speedKph": round(speed, 2),
        "coolantTempC": round(coolant, 2),
        "engineLoadPct": round(engine_load, 2),
        "throttlePositionPct": round(throttle, 2),
        "fuelLevelPct": round(fuel, 2),
        "dtcs": dtcs
    }


def start_simulation():

    print("AutoDiag Vehicle Simulator Started")
    print("Vehicle:", VEHICLE_ID)
    print("Backend:", API_URL)
    print("Sending telemetry every 3 seconds...")
    print("Press CTRL+C to stop.\n")

    while True:

        telemetry = generate_telemetry()

        try:
            response = requests.post(
                API_URL,
                json=telemetry,
                timeout=90  # a sleeping free Render service takes up to a minute to wake
            )

            response.raise_for_status()

            print("Telemetry sent successfully")
            print(response.json())
            print("-" * 50)

        except requests.RequestException as error:
            print("Failed to send telemetry:", error)

        time.sleep(3)


if __name__ == "__main__":

    try:
        start_simulation()

    except KeyboardInterrupt:
        print("\nSimulator stopped.")

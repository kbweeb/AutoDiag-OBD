"""
Synthetic vehicle histories for training.

There is no labelled dataset of real repairs yet, so the model learns from a simulator: each simulated
car gets one root cause (or none), an onset date and a progression speed. Its daily drives are generated
reading by reading (drive cycle, warm-up, idle, cruise, Ghana-level ambient temperatures), the fault
distorts those readings as it develops, and the ECU sets fault codes with severity-dependent
probability. Confounders are added on purpose so the model cannot just memorise codes:
  * codes cleared recently by a mechanic, faults that have not set a code yet,
  * spurious one-off codes, old repaired faults still visible in history,
  * an unrelated EVAP code on top of the real fault, short histories, aggressive drivers.

Labels per car: root cause, fault severity now (0-1), days since onset, days until critical,
and the probability of each prognosis outcome within 30 days.
"""
import math

import numpy as np

from .catalog import BASELINE_DAILY_HAZARD, BY_ID, CAUSE_IDS, DTC_VOCAB, SYSTEMS
from .features import COOLANT, LOAD, RPM, SPEED, THROTTLE, VehicleHistory, summarize

HISTORY_DAYS = 60
SAMPLES_PER_DAY = 120
RECENT_SAMPLES = 200
RISK_HORIZON_DAYS = 30
CRITICAL_SEVERITY = 0.85
TTC_CAP_DAYS = 365.0
SYSTEM_IDS = list(SYSTEMS)


class Car:
    def __init__(self, rng: np.random.Generator):
        self.idle_rpm = rng.normal(760, 40)
        self.thermostat = rng.normal(90, 2.5)
        self.aggr = rng.beta(2, 3)
        self.ambient = rng.uniform(24, 33)
        self.cylinders = 6 if rng.random() < 0.12 else 4
        self.age_years = rng.uniform(0, 25)
        self.age_known = rng.random() > 0.3
        self.drive_prob = rng.uniform(0.55, 0.95)
        self.highway_bias = rng.uniform(0.05, 0.45)


def _drive(rng, car: Car, d: int, n: int) -> dict:
    """Healthy readings for d days x n samples (one drive per day)."""
    idle_frac = rng.uniform(0.15, 0.35, (d, 1))
    cruise_frac = np.clip(car.highway_bias + rng.normal(0, 0.1, (d, 1)), 0.0, 0.6)
    u = rng.random((d, n))
    state = np.where(u < idle_frac, 0, np.where(u < idle_frac + cruise_frac, 2, 1))
    warm_n = max(2, int(n * 0.1))
    state[:, :warm_n] = np.minimum(state[:, :warm_n], 1)       # drives start idle/city
    spd = np.where(state == 0, 0.0,
                   np.where(state == 1, rng.uniform(8, 50, (d, n)), rng.uniform(50, 115, (d, n))))
    ratio = np.where(spd < 25, 34, np.where(spd < 50, 27, np.where(spd < 80, 21, 18)))
    rpm = np.where(state == 0, car.idle_rpm + rng.normal(0, 14, (d, n)),
                   700 + spd * ratio * rng.uniform(0.85, 1.1, (d, n)) + car.aggr * 500 * rng.random((d, n)))
    thr = np.where(state == 0, 13 + rng.normal(0, 1, (d, n)),
                   15 + spd * 0.22 + car.aggr * 20 * rng.random((d, n)) + rng.normal(0, 5, (d, n)))
    thr = np.clip(thr, 5, 100)
    load = np.where(state == 0, 22 + rng.normal(0, 2, (d, n)), 18 + 0.9 * (thr - 12) + rng.normal(0, 4, (d, n)))
    load = np.clip(load, 5, 100)
    ambient = car.ambient + rng.normal(0, 2, (d, 1))
    ss = (car.thermostat + (ambient - 28) * 0.25 + load * 0.03
          + np.where(state == 0, 4 + rng.normal(0, 2, (d, n)), rng.normal(0, 1.2, (d, n))))
    warm = np.minimum(1.0, (np.arange(n) + 1) / warm_n)[None, :]
    return {"rpm": rpm, "spd": spd, "cool": ss, "load": load, "thr": thr, "state": state,
            "ambient": ambient, "warm": warm}


def _finish(r: dict) -> np.ndarray:
    cool = r["ambient"] + (r["cool"] - r["ambient"]) * r["warm"]
    cool = np.where(r.get("cool_override_mask", False), r.get("cool_override", 0), cool)
    arr = np.stack([r["rpm"], r["spd"], cool, r["load"], r["thr"]], axis=-1)
    arr[..., RPM] = np.clip(arr[..., RPM], 0, 8000)
    arr[..., SPEED] = np.clip(arr[..., SPEED], 0, 250)
    arr[..., LOAD] = np.clip(arr[..., LOAD], 0, 100)
    arr[..., THROTTLE] = np.clip(arr[..., THROTTLE], 0, 100)
    return arr


def _apply_fault(rng, cause: str, r: dict, s: np.ndarray, p: dict) -> None:
    """Distort readings in place. s is (d, 1) severity per day."""
    d, n = r["rpm"].shape
    idle = r["state"] == 0
    moving = ~idle
    cruise = r["state"] == 2
    noise = lambda sd: rng.normal(0, 1, (d, n)) * sd

    if cause == "thermostat_stuck_open":
        r["cool"] -= s * (6 + 0.28 * r["spd"])
    elif cause == "thermostat_stuck_closed":
        r["cool"] += s * (12 + 0.18 * r["load"]) + np.abs(noise(3 * s))
    elif cause == "coolant_leak":
        r["cool"] += s * (6 + 0.12 * r["load"]) + np.abs(noise(5 * s))
    elif cause == "radiator_fan_failure":
        r["cool"] += np.where(idle, s * 22, np.where(r["spd"] < 30, s * 10, s * 1)) + noise(1.5 * s)
    elif cause == "water_pump_failure":
        r["cool"] += s * (10 + 0.2 * r["load"] + 0.004 * r["rpm"]) + noise(2 * s)
    elif cause == "ect_sensor_fault":
        hit = rng.random((d, n)) < (0.04 + 0.45 * s)
        sub = p["subtype"]
        value = {"P0117": 139.0, "P0118": -40.0}.get(sub)
        r["cool_override_mask"] = hit
        r["cool_override"] = value if value is not None else r["cool"] + noise(30)
    elif cause in ("ignition_coil_failure", "worn_spark_plugs", "injector_leak_rich"):
        jitter = {"ignition_coil_failure": 75, "worn_spark_plugs": 45, "injector_leak_rich": 22}[cause]
        r["rpm"] += np.where(idle, noise(jitter * s) - 30 * s, 0)
        r["load"] += np.where(idle, 4 * s, 2.5 * s) if cause != "injector_leak_rich" else 0
    elif cause == "vacuum_leak":
        r["rpm"] += np.where(idle, 180 * s + noise(22 * s), 0)
        r["load"] -= np.where(idle, 7 * s, 0)
    elif cause == "dirty_maf_sensor":
        r["load"] *= (1 - 0.22 * s)
        r["rpm"] += np.where(idle, noise(15 * s), 0)
    elif cause == "fuel_delivery_weak":
        hard = r["thr"] > 30
        r["load"] += np.where(hard, 10 * s, 0)
        r["rpm"] -= np.where(hard, 150 * s, 0)
        stall = moving & (rng.random((d, n)) < 0.012 * s)
        r["rpm"] = np.where(stall, 0, r["rpm"])
    elif cause == "o2_sensor_aging":
        r["rpm"] += np.where(idle, noise(8 * s), 0)
    elif cause == "idle_control_fault":
        r["rpm"] += np.where(idle, -230 * s + noise(40 * s), 0)
        dip = idle & (rng.random((d, n)) < 0.12 * s)
        r["rpm"] = np.where(dip, rng.uniform(320, 470, (d, n)), r["rpm"])
    elif cause == "vss_fault":
        drop = moving & (rng.random((d, n)) < 0.04 + 0.6 * s)
        r["spd"] = np.where(drop, 0, r["spd"])
    elif cause == "crank_cam_sensor":
        cut = moving & (rng.random((d, n)) < 0.015 + 0.08 * s)
        r["rpm"] = np.where(cut, 0, r["rpm"])
    elif cause == "transmission_slip":
        r["rpm"] = np.where(moving, r["rpm"] * (1 + 0.3 * s * (0.5 + r["load"] / 100)), r["rpm"])
    elif cause == "egr_flow_low":
        r["load"] += np.where(cruise, 1.5 * s, 0)
    elif cause == "low_oil_pressure":
        r["cool"] += 5 * s
    elif cause == "charging_system":
        dip = idle & (rng.random((d, n)) < 0.08 * np.maximum(s - 0.6, 0))
        r["rpm"] = np.where(dip, rng.uniform(380, 490, (d, n)), r["rpm"])


def _bern(rng, prob):
    return rng.random(np.shape(prob)) < np.clip(prob, 0, 1)


def _fault_codes(rng, cause: str, s: np.ndarray, summ: np.ndarray, p: dict) -> dict[str, np.ndarray]:
    """Per-day boolean arrays: did the ECU report this code on this day."""
    s = s[:, 0]
    on = s >= 0.12
    from .features import FI
    cool_max = summ[:, FI["coolantMax"]]
    drive_cool = summ[:, FI["coolantAvg"]]
    codes: dict[str, np.ndarray] = {}

    def add(code, prob):
        codes[code] = codes.get(code, np.zeros_like(on)) | (_bern(rng, prob) & on)

    overheat = np.where(cool_max >= 112, 0.8, 0.0)
    if cause == "thermostat_stuck_open":
        add("P0128", np.clip((84 - drive_cool) / 10, 0, 0.9))
    elif cause in ("thermostat_stuck_closed", "coolant_leak", "water_pump_failure"):
        add("P0217", overheat)
        if cause == "coolant_leak":
            add("P0115", 0.08 * s)
    elif cause == "radiator_fan_failure":
        if p["fan_code"]:
            add("P0480", 0.2 + 0.6 * s)
        add("P0217", overheat)
    elif cause == "ect_sensor_fault":
        add(p["subtype"], 0.3 + 0.6 * s)
    elif cause == "ignition_coil_failure":
        add(f"P030{p['cyl']}", 0.15 + 0.85 * s)
        add("P0300", 0.2 * s)
        add("P0420", 0.5 * np.clip((s - 0.6) / 0.4, 0, 1))
    elif cause == "worn_spark_plugs":
        add("P0300", np.where(s > 0.2, 0.1 + 0.6 * s, 0))
        for c in range(1, p["cyls"] + 1):
            add(f"P030{c}", 0.12 * s)
        add("P0420", 0.35 * np.clip((s - 0.65) / 0.35, 0, 1))
    elif cause == "vacuum_leak":
        add("P0171", 0.2 + 0.7 * s)
        add("P0507", 0.6 * s)
        add("P0300", 0.1 * s)
    elif cause == "dirty_maf_sensor":
        add("P0101", 0.5 * s)
        add("P0100", 0.15 * s)
        add("P0171", 0.3 * s)
    elif cause == "fuel_delivery_weak":
        add("P0171", 0.5 * s)
        add("P0300", 0.25 * s)
    elif cause == "o2_sensor_aging":
        add("P0133", 0.3 + 0.6 * s)
        add("P0130", 0.2 * s)
    elif cause == "catalyst_degraded":
        add("P0420", 0.4 + 0.6 * s)
    elif cause == "evap_leak":
        add(p["subtype"], 0.4 + 0.5 * s)
    elif cause == "idle_control_fault":
        add("P0505", 0.3 + 0.5 * s)
        add("P0506", 0.5 * s)
    elif cause == "vss_fault":
        add("P0500", 0.3 + 0.6 * s)
    elif cause == "crank_cam_sensor":
        add(p["subtype"], 0.3 + 0.6 * s)
    elif cause == "injector_leak_rich":
        add("P0172", 0.3 + 0.6 * s)
        add("P0300", 0.1 * s)
    elif cause == "transmission_slip":
        add("P0700", 0.2 + 0.7 * s)
    elif cause == "egr_flow_low":
        add("P0401", 0.3 + 0.6 * s)
    elif cause == "low_oil_pressure":
        add(p["subtype"], 0.3 + 0.6 * s)
    elif cause == "charging_system":
        add("P0562", 0.3 + 0.6 * s)
    return codes


def _params(rng, cause: str, car: Car) -> dict:
    p: dict = {}
    if cause == "ect_sensor_fault":
        p["subtype"] = rng.choice(["P0117", "P0118", "P0115"])
    elif cause == "ignition_coil_failure":
        p["cyl"] = int(rng.integers(1, car.cylinders + 1))
    elif cause == "worn_spark_plugs":
        p["cyls"] = car.cylinders
    elif cause == "radiator_fan_failure":
        p["fan_code"] = rng.random() < 0.6
    elif cause == "evap_leak":
        p["subtype"] = rng.choice(["P0455", "P0442"])
    elif cause == "crank_cam_sensor":
        p["subtype"] = rng.choice(["P0335", "P0340"])
    elif cause == "low_oil_pressure":
        p["subtype"] = "P0524" if rng.random() < 0.7 else "P0520"
    return p


def _severity_curve(onset_ago: float, T: float, k: float, days_ago: np.ndarray) -> np.ndarray:
    t = onset_ago - days_ago
    return np.where(t >= 0, np.clip((np.maximum(t, 0) / T) ** k, 0, 1), 0.0)


def _risk_labels(cause_id: str, onset_ago: float, T: float, k: float, age: float) -> np.ndarray:
    cause = BY_ID[cause_id]
    future = -np.arange(1, RISK_HORIZON_DAYS + 1, dtype=float)            # days_ago < 0 = future
    s_future = _severity_curve(onset_ago, T, k, future) if cause_id != "healthy" else np.zeros_like(future)
    base = BASELINE_DAILY_HAZARD * (1 + age / 10)
    out = []
    for sys_id in SYSTEM_IDS:
        h = cause.consequences.get(sys_id, 0.0) * s_future ** 1.5 + base
        out.append(1 - math.exp(-float(h.sum())))
    return np.asarray(out)


def simulate(rng: np.random.Generator, cause_id: str) -> tuple[VehicleHistory, dict]:
    car = Car(rng)
    cause = BY_ID[cause_id]
    days_ago_all = np.arange(HISTORY_DAYS - 1, -1, -1, dtype=float)

    # history length: most cars have the full window, some were connected recently
    hist_days = HISTORY_DAYS if rng.random() > 0.12 else int(rng.integers(1, 8))
    driven = (rng.random(HISTORY_DAYS) < car.drive_prob) & (days_ago_all < hist_days)
    driven[-1] = True  # today

    # fault timeline
    if cause_id == "healthy":
        s_now, T, k, onset_ago = 0.0, 1.0, 1.0, math.nan
    else:
        T = rng.uniform(*cause.progression)
        k = rng.uniform(0.6, 2.0)
        s_now = 0.12 + 0.88 * rng.beta(1.6, 1.6)
        onset_ago = T * s_now ** (1 / k)

    d_ago = days_ago_all[driven]
    D = len(d_ago)
    r = _drive(rng, car, D, SAMPLES_PER_DAY)
    s_day = (_severity_curve(onset_ago, T, k, d_ago)[:, None] if cause_id != "healthy"
             else np.zeros((D, 1)))
    params = _params(rng, cause_id, car)

    # old repaired fault, visible only in older history
    old_fault = None
    if rng.random() < (0.18 if cause_id == "healthy" else 0.08):
        old_fault = CAUSE_IDS[int(rng.integers(1, len(CAUSE_IDS)))]
        fixed_ago = rng.uniform(10, 45)
        start_ago = fixed_ago + rng.uniform(5, 30)
        old_s = np.where((d_ago >= fixed_ago) & (d_ago <= start_ago), rng.uniform(0.3, 0.9), 0.0)[:, None]
        old_params = _params(rng, old_fault, car)
        if old_fault != cause_id:
            _apply_fault(rng, old_fault, r, old_s, old_params)

    if cause_id != "healthy":
        _apply_fault(rng, cause_id, r, s_day, params)

    readings = _finish(r)
    # today's drive is the "recent window": regenerate it at full length
    today = _drive(rng, car, 1, RECENT_SAMPLES)
    if cause_id != "healthy":
        _apply_fault(rng, cause_id, today, np.full((1, 1), s_now), params)
    today_arr = _finish(today)[0]

    table = summarize(readings)
    table[-1] = summarize(today_arr)
    codes = _fault_codes(rng, cause_id, s_day, table, params) if cause_id != "healthy" else {}
    if old_fault is not None:
        old_codes = _fault_codes(rng, old_fault, old_s, table, old_params)
        for c, v in old_codes.items():
            codes[c] = codes.get(c, np.zeros(D, bool)) | v

    # confounders on the fault codes
    if cause_id != "healthy":
        roll = rng.random()
        if roll < 0.12:             # codes cleared recently: nothing reported for the last few days
            cleared = rng.uniform(0, 6)
            for c in codes:
                codes[c] = codes[c] & (d_ago > cleared)
        elif roll < 0.22 and cause_id not in ("o2_sensor_aging", "catalyst_degraded", "evap_leak",
                                               "egr_flow_low", "charging_system", "low_oil_pressure"):
            codes = {}              # no code set yet, only the readings show it
    if rng.random() < 0.12:         # spurious one-off code
        c = DTC_VOCAB[int(rng.integers(len(DTC_VOCAB)))]
        arr = codes.get(c, np.zeros(D, bool)).copy()
        arr[int(rng.integers(0, max(1, D - 1)))] = True
        codes[c] = arr
    if cause_id not in ("healthy", "evap_leak") and rng.random() < 0.08:   # unrelated loose fuel cap
        codes["P0455"] = codes.get("P0455", np.zeros(D, bool)) | (rng.random(D) < 0.5)

    dtc_days = {c: d_ago[v] for c, v in codes.items() if v.any()}
    active_now = {c for c, days in dtc_days.items() if (days == 0).any()}

    history = VehicleHistory(
        days_ago=d_ago, table=table, dtc_days=dtc_days, recent=table[-1].copy(),
        active_now=active_now, age_years=car.age_years if car.age_known else math.nan,
    )

    if cause_id == "healthy" or not cause.can_become_critical:
        ttc = TTC_CAP_DAYS
    elif s_now >= CRITICAL_SEVERITY:
        ttc = 0.0
    else:
        ttc = min(TTC_CAP_DAYS, T * CRITICAL_SEVERITY ** (1 / k) - onset_ago)

    labels = {
        "cause": cause_id,
        "severity": s_now,
        "onset_days": onset_ago,
        "ttc_days": ttc,
        "risks": _risk_labels(cause_id, onset_ago, T, k, car.age_years),
    }
    return history, labels

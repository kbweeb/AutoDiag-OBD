"""
Feature extraction shared by training (simulator output) and inference (backend payload).

Data the model sees:
  * daily summaries: one row per day the car was driven (the backend aggregates its telemetry table
    into exactly these fields; `summarize()` is the Python reference implementation),
  * the recent window: the latest raw readings, summarised the same way,
  * fault-code history: on which days each code was reported, and which are active now,
  * vehicle age.

Keep `summarize()` and the backend's SQL in TelemetryRepository.dailySummaries in step.
"""
import math
from dataclasses import dataclass, field

import numpy as np

from .catalog import DTC_VOCAB

# Columns of a raw reading array.
RPM, SPEED, COOLANT, LOAD, THROTTLE = 0, 1, 2, 3, 4

# Daily summary fields (camelCase = JSON names sent by the backend).
FIELDS = [
    "samples", "rpmAvg", "speedAvg", "coolantAvg", "coolantMax", "coolantSqAvg", "loadAvg", "throttleAvg",
    "idleSamples", "idleRpmAvg", "idleRpmSqAvg", "idleCoolantAvg", "idleLoadAvg", "lowIdleSamples",
    "cruiseSamples", "cruiseCoolantAvg", "cruiseRpmPerKph", "cruiseLoadAvg",
    "movingStallSamples", "implausibleCoolantSamples", "speedDropoutSamples",
]
FI = {f: i for i, f in enumerate(FIELDS)}

# Per-day metrics derived from the summary, used for trends. Unit and label drive the evidence text.
METRICS = {
    "coolantAvg": ("average coolant temperature", "°C"),
    "coolantMax": ("peak coolant temperature", "°C"),
    "coolantStd": ("coolant temperature swings", "°C"),
    "idleCoolantAvg": ("coolant temperature at idle", "°C"),
    "cruiseCoolantAvg": ("coolant temperature at cruising speed", "°C"),
    "idleRpmAvg": ("idle speed", "rpm"),
    "idleRpmStd": ("idle roughness (rpm variation at idle)", "rpm"),
    "idleLoadAvg": ("engine load at idle", "%"),
    "cruiseRpmPerKph": ("engine rpm per km/h at cruise", "rpm per km/h"),
    "cruiseLoadAvg": ("engine load at cruise", "%"),
    "rpmAvg": ("average engine speed", "rpm"),
    "lowIdleRate": ("share of idle time below 500 rpm", "%"),
    "stallRate": ("engine cut-outs while moving", "% of readings"),
    "implausibleRate": ("impossible coolant readings", "% of readings"),
    "dropoutRate": ("speed-signal dropouts while driving", "% of readings"),
    "loadPerThrottle": ("engine load per unit of throttle", "ratio"),
}
METRIC_NAMES = list(METRICS)
PERCENT_METRICS = {"lowIdleRate", "stallRate", "implausibleRate", "dropoutRate"}

BASELINE_MIN_DAYS_AGO = 14
TREND_WINDOW_DAYS = 21
MISFIRE_CODES = [f"P030{i}" for i in range(1, 7)]


def _masked_mean(x, mask):
    n = mask.sum(axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n > 0, np.where(mask, x, 0.0).sum(axis=-1) / np.maximum(n, 1), np.nan)


def summarize(readings: np.ndarray) -> np.ndarray:
    """(..., n, 5) readings [rpm, speed, coolant, load, throttle] -> (..., len(FIELDS)) summary."""
    r = np.asarray(readings, dtype=np.float64)
    rpm, spd, cool, load, thr = (r[..., i] for i in range(5))
    allm = np.ones_like(rpm, dtype=bool)
    idle = (spd < 2) & (rpm >= 300)
    low_idle = (spd < 2) & (rpm > 0) & (rpm < 500)
    cruise = spd >= 50
    moving_stall = (spd > 5) & (rpm < 300)
    implausible = (cool < -20) | (cool > 130)
    dropout = (spd < 1) & (rpm > 1800) & (load > 40)
    with np.errstate(invalid="ignore", divide="ignore"):
        rpm_per_kph = np.where(cruise, rpm / np.maximum(spd, 1), 0.0)
    out = [
        allm.sum(axis=-1).astype(float),
        _masked_mean(rpm, allm), _masked_mean(spd, allm), _masked_mean(cool, allm),
        np.max(cool, axis=-1), _masked_mean(cool * cool, allm),
        _masked_mean(load, allm), _masked_mean(thr, allm),
        idle.sum(axis=-1).astype(float), _masked_mean(rpm, idle), _masked_mean(rpm * rpm, idle),
        _masked_mean(cool, idle), _masked_mean(load, idle), low_idle.sum(axis=-1).astype(float),
        cruise.sum(axis=-1).astype(float), _masked_mean(cool, cruise), _masked_mean(rpm_per_kph, cruise),
        _masked_mean(load, cruise),
        moving_stall.sum(axis=-1).astype(float), implausible.sum(axis=-1).astype(float),
        dropout.sum(axis=-1).astype(float),
    ]
    return np.stack(out, axis=-1)


def _std(sq_avg, avg):
    with np.errstate(invalid="ignore"):
        return np.sqrt(np.maximum(sq_avg - avg * avg, 0.0))


def derive_metrics(table: np.ndarray) -> np.ndarray:
    """(D, len(FIELDS)) daily summaries -> (D, len(METRICS)) derived metrics."""
    t = np.atleast_2d(table)
    g = lambda f: t[:, FI[f]]
    samples = np.maximum(g("samples"), 1)
    idle_all = np.maximum(g("idleSamples") + g("lowIdleSamples"), 1)
    moving = np.maximum(samples - g("idleSamples"), 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        cols = {
            "coolantAvg": g("coolantAvg"),
            "coolantMax": g("coolantMax"),
            "coolantStd": _std(g("coolantSqAvg"), g("coolantAvg")),
            "idleCoolantAvg": g("idleCoolantAvg"),
            "cruiseCoolantAvg": g("cruiseCoolantAvg"),
            "idleRpmAvg": g("idleRpmAvg"),
            "idleRpmStd": _std(g("idleRpmSqAvg"), g("idleRpmAvg")),
            "idleLoadAvg": g("idleLoadAvg"),
            "cruiseRpmPerKph": g("cruiseRpmPerKph"),
            "cruiseLoadAvg": g("cruiseLoadAvg"),
            "rpmAvg": g("rpmAvg"),
            "lowIdleRate": 100 * g("lowIdleSamples") / idle_all,
            "stallRate": 100 * g("movingStallSamples") / moving,
            "implausibleRate": 100 * g("implausibleCoolantSamples") / samples,
            "dropoutRate": 100 * g("speedDropoutSamples") / moving,
            "loadPerThrottle": g("loadAvg") / np.maximum(g("throttleAvg"), 1),
        }
    return np.stack([cols[m] for m in METRIC_NAMES], axis=-1)


@dataclass
class VehicleHistory:
    """Everything the model needs about one vehicle at one point in time."""
    days_ago: np.ndarray                    # (D,) days before the reference day, 0 = today
    table: np.ndarray                       # (D, len(FIELDS)) daily summaries
    dtc_days: dict[str, np.ndarray]         # code -> days_ago values on which it was reported
    recent: np.ndarray | None               # (len(FIELDS),) summary of the latest raw readings
    active_now: set[str] = field(default_factory=set)
    age_years: float = math.nan


def _slope(x_days_ago, y):
    ok = ~np.isnan(y)
    if ok.sum() < 4:
        return math.nan
    x = -x_days_ago[ok].astype(float)
    y = y[ok]
    x = x - x.mean()
    denom = (x * x).sum()
    return float((x * (y - y.mean())).sum() / denom) if denom > 0 else math.nan


def _nanmean(a):
    a = a[~np.isnan(a)]
    return float(a.mean()) if a.size else math.nan


def _nanmedian(a):
    a = a[~np.isnan(a)]
    return float(np.median(a)) if a.size else math.nan


def _nanmax(a):
    a = a[~np.isnan(a)]
    return float(a.max()) if a.size else math.nan


METRIC_STATS = ["now", "recent", "baseline", "delta", "slope", "max7"]
DTC_STATS = ["active", "days30", "daysAll", "firstAgo", "lastAgo"]


def feature_names() -> list[str]:
    names = [f"{m}__{s}" for m in METRIC_NAMES for s in METRIC_STATS]
    names += [f"{c}__{s}" for c in DTC_VOCAB for s in DTC_STATS]
    names += ["dtc__nActive", "dtc__nDistinct30", "dtc__otherActive", "dtc__otherDays30",
              "dtc__misfireCyls30", "dtc__misfireDays30",
              "veh__ageYears", "veh__historyDays", "veh__spanDays"]
    return names


FEATURE_NAMES = feature_names()


def metric_summary(h: VehicleHistory) -> dict[str, dict[str, float]]:
    """Per-metric now/recent/baseline/delta/slope/max7, also used by the predictor for evidence."""
    order = np.argsort(h.days_ago)
    days_ago = h.days_ago[order]
    metrics = derive_metrics(h.table[order]) if len(days_ago) else np.empty((0, len(METRIC_NAMES)))
    now = derive_metrics(h.recent[None, :])[0] if h.recent is not None else np.full(len(METRIC_NAMES), np.nan)
    recent_rows = metrics[:3]
    base_mask = days_ago >= BASELINE_MIN_DAYS_AGO
    trend_mask = days_ago <= TREND_WINDOW_DAYS
    week_mask = days_ago <= 7
    out = {}
    for j, m in enumerate(METRIC_NAMES):
        col = metrics[:, j]
        recent = _nanmean(recent_rows[:, j]) if len(recent_rows) else math.nan
        baseline = _nanmedian(col[base_mask])
        out[m] = {
            "now": float(now[j]),
            "recent": recent,
            "baseline": baseline,
            "delta": recent - baseline if not (math.isnan(recent) or math.isnan(baseline)) else math.nan,
            "slope": _slope(days_ago[trend_mask], col[trend_mask]),
            "max7": _nanmax(col[week_mask]),
        }
    return out


def extract(h: VehicleHistory) -> np.ndarray:
    feats: list[float] = []
    ms = metric_summary(h)
    for m in METRIC_NAMES:
        feats += [ms[m][s] for s in METRIC_STATS]

    n_other_active, other_days = 0, set()
    for code in h.active_now:
        if code not in DTC_VOCAB:
            n_other_active += 1
    for code, days in h.dtc_days.items():
        if code not in DTC_VOCAB:
            other_days.update(int(d) for d in days if d <= 30)

    distinct30 = 0
    misfire_cyls, misfire_days = 0, set()
    for code in DTC_VOCAB:
        days = np.asarray(h.dtc_days.get(code, []), dtype=float)
        d30 = days[days <= 30]
        if code in MISFIRE_CODES and d30.size:
            misfire_cyls += 1
        if code.startswith("P030") and d30.size:
            misfire_days.update(int(d) for d in d30)
        if d30.size:
            distinct30 += 1
        feats += [
            1.0 if code in h.active_now else 0.0,
            float(np.unique(d30).size),
            float(np.unique(days).size),
            float(days.max()) if days.size else math.nan,
            float(days.min()) if days.size else math.nan,
        ]
    span = float(h.days_ago.max()) if len(h.days_ago) else 0.0
    feats += [
        float(len(h.active_now)), float(distinct30), float(n_other_active), float(len(other_days)),
        float(misfire_cyls), float(len(misfire_days)),
        h.age_years, float(len(h.days_ago)), span,
    ]
    return np.asarray(feats, dtype=np.float32)


# ---------------------------------------------------------------- inference-side conversion

def readings_to_array(readings) -> np.ndarray:
    """List of Telemetry models/dicts -> (n, 5) array."""
    rows = []
    for t in readings:
        g = (lambda k: getattr(t, k)) if not isinstance(t, dict) else t.get
        rows.append([g("rpm") or 0, g("speedKph") or 0, g("coolantTempC") or 0,
                     g("engineLoadPct") or 0, g("throttlePositionPct") or 0])
    return np.asarray(rows, dtype=np.float64).reshape(-1, 5)


def summary_dict_to_row(d: dict) -> np.ndarray:
    """Backend daily summary (JSON dict) -> FIELDS row. Missing averages become NaN."""
    row = np.full(len(FIELDS), np.nan)
    for f, i in FI.items():
        v = d.get(f)
        if v is not None:
            row[i] = float(v)
    for f in ("samples", "idleSamples", "lowIdleSamples", "cruiseSamples", "movingStallSamples",
              "implausibleCoolantSamples", "speedDropoutSamples"):
        if math.isnan(row[FI[f]]):
            row[FI[f]] = 0.0
    return row

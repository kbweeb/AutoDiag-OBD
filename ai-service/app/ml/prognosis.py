"""
30-day risk of each outcome (overheating, engine damage, breakdown...), computed instead of learned.

Each root cause in catalog.py has a daily hazard per outcome at full severity. Given the model's probability
for each cause, how developed the fault is now, and how fast it is heading for critical, the expected risk is

    risk(outcome) = sum over causes c of  P(c) * (1 - exp(-sum_{day=1..30} hazard_c(outcome) * s_c(day)^1.5 + baseline))

where s_c(day) is the fault's projected severity on that day. This is the same hazard model the simulator
uses to create the training labels, so it needs no extra trained models, is exact in expectation, and is
easy to explain.
"""
import math

import numpy as np

from .catalog import BASELINE_DAILY_HAZARD, BY_ID, SYSTEMS
from .simulator import CRITICAL_SEVERITY, RISK_HORIZON_DAYS

SYSTEM_IDS = list(SYSTEMS)
DEFAULT_AGE_YEARS = 10.0
_DAYS = np.arange(1, RISK_HORIZON_DAYS + 1, dtype=float)


def _severity_path(cause_id: str, s_now: float, ttc: float | None, is_top: bool) -> np.ndarray:
    cause = BY_ID[cause_id]
    if cause_id == "healthy":
        return np.zeros_like(_DAYS)
    if is_top and ttc is not None and cause.can_become_critical and s_now < CRITICAL_SEVERITY:
        rate = (CRITICAL_SEVERITY - s_now) / max(ttc, 1.0)
    else:
        rate = 1.0 / (sum(cause.progression) / 2)      # typical progression speed for this fault
    return np.clip(s_now + rate * _DAYS, 0.0, 1.0)


def risk_30d(cause_probs: dict[str, float], s_now: float, ttc: float | None, age_years: float) -> dict[str, float]:
    age = DEFAULT_AGE_YEARS if age_years is None or math.isnan(age_years) else age_years
    base = BASELINE_DAILY_HAZARD * (1 + age / 10) * RISK_HORIZON_DAYS
    top = max(cause_probs, key=cause_probs.get)
    out = dict.fromkeys(SYSTEM_IDS, 0.0)
    for cause_id, p in cause_probs.items():
        if p < 0.005:
            continue
        path = _severity_path(cause_id, s_now, ttc, cause_id == top) ** 1.5
        cons = BY_ID[cause_id].consequences
        for sys_id in SYSTEM_IDS:
            out[sys_id] += p * (1 - math.exp(-(cons.get(sys_id, 0.0) * path.sum() + base)))
    return out

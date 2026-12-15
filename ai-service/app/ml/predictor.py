"""
Runs the trained model on a diagnose request and turns its outputs into a diagnosis
(root cause, how it happened, when it started, what to do) and a prognosis (what happens next).
"""
import logging
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np

from ..schemas import (CauseScore, DiagnoseRequest, ModelAnalysis, Onset, Prognosis, RiskItem,
                       RootCauseResult)
from .catalog import BY_ID, SYSTEMS, severity_for
from .prognosis import risk_30d
from .features import (FIELDS, METRICS, PERCENT_METRICS, VehicleHistory, extract, metric_summary,
                       readings_to_array, summarize, summary_dict_to_row)

log = logging.getLogger(__name__)

DISCLAIMER = ("Model trained on simulated fault histories; treat it as a strong hint for where to look, "
              "and confirm with a hands-on inspection before replacing parts.")
LOW_CONFIDENCE = 0.45
MIN_ALT_CONFIDENCE = 0.05
MIN_RISK_TO_SHOW = 0.05
MIN_SAMPLES = 30  # readings needed before the model's opinion is worth showing
MAX_CONFIDENCE = 0.98  # trained on simulated data: never claim certainty

# Where a rising/falling metric becomes a problem, for trend forecasts: (direction, limit, what it means)
DANGER = {
    "coolantMax": (+1, 112, "the overheating range"),
    "coolantAvg": (+1, 105, "the overheating range"),
    "idleCoolantAvg": (+1, 108, "the overheating range at idle"),
    "cruiseCoolantAvg": (+1, 108, "the overheating range at speed"),
    "idleRpmAvg": (-1, 550, "the range where the engine stalls"),
    "idleRpmStd": (+1, 70, "a constant, noticeable shake"),
    "lowIdleRate": (+1, 25, "frequent stalling at idle"),
    "stallRate": (+1, 2, "frequent cut-outs"),
}


def _fmt(metric: str, v: float) -> str:
    unit = METRICS[metric][1]
    if metric in PERCENT_METRICS:
        return f"{v:.1f}%"
    if unit == "ratio":
        return f"{v:.2f}"
    if unit == "rpm per km/h":
        return f"{v:.1f} rpm per km/h"
    return f"{v:.0f} {unit}" if unit != "%" else f"{v:.0f}%"


def _age_from(req: DiagnoseRequest, ref: date) -> float:
    year = req.vehicleYear
    if year is None and req.vehicleDescription:
        m = re.search(r"\b(19[89]\d|20\d\d)\b", req.vehicleDescription)
        year = int(m.group(1)) if m else None
    return float(max(0, ref.year - year)) if year else math.nan


class Predictor:
    def __init__(self, bundle: dict):
        self.bundle = bundle
        self.models = bundle["models"]
        self.classes: list[str] = bundle["classes"]
        self.systems: list[str] = bundle["systems"]
        self.reference: dict = bundle["reference"]
        self.version: str = bundle["version"]
        self.metrics: dict = bundle.get("metrics", {})

    @classmethod
    def load(cls, path: Path) -> "Predictor | None":
        if not path.exists():
            log.warning("No trained model at %s; run `python -m app.ml.train`. Using the knowledge base only.", path)
            return None
        try:
            p = cls(joblib.load(path))
            log.info("Loaded diagnosis model %s (trained %s)", p.version, p.bundle.get("trainedAt"))
            return p
        except Exception as exc:
            log.error("Could not load model %s: %s", path, exc)
            return None

    # ------------------------------------------------------------------ input conversion

    @staticmethod
    def build_history(req: DiagnoseRequest, min_samples: int = MIN_SAMPLES) -> tuple[VehicleHistory, date] | None:
        readings = list(req.recent or [])
        if req.telemetry is not None and not readings:
            readings = [req.telemetry]
        if not readings and not req.dailyHistory:
            return None

        # reference day = the last day the car was driven (the backend groups days in its own time zone)
        stamps = [t.timestamp for t in readings if t.timestamp is not None]
        if req.dailyHistory:
            ref = max(d.day for d in req.dailyHistory)
        elif stamps:
            ref = max(stamps).astimezone(timezone.utc).date() if max(stamps).tzinfo else max(stamps).date()
        else:
            ref = datetime.now(timezone.utc).date()

        rows, days_ago, dtc_days = [], [], {}
        for d in req.dailyHistory:
            ago = (ref - d.day).days
            if ago < 0:
                continue
            rows.append(summary_dict_to_row(d.model_dump()))
            days_ago.append(ago)
            for code, n in (d.dtcCounts or {}).items():
                if n and n > 0:
                    dtc_days.setdefault(code.strip().upper(), []).append(ago)

        # The model was trained with "now" = a whole day of driving, so the latest day's summary is the
        # best match. Raw readings are only used when the backend sent no summary for that day.
        if 0 not in days_ago and readings:
            rows.append(summarize(readings_to_array(readings)))
            days_ago.append(0)
        if not rows:
            return None
        table = np.vstack(rows)
        if table[:, FIELDS.index("samples")].sum() < min_samples:
            return None  # too little data to say anything better than the knowledge base
        active = {c.strip().upper() for c in (req.dtcs or []) if c.strip()}
        for t in readings[-20:]:
            active |= {c.strip().upper() for c in (t.dtcs or []) if c.strip()}
        for c in active:
            if 0 not in dtc_days.setdefault(c, []):
                dtc_days[c].append(0)

        h = VehicleHistory(
            days_ago=np.asarray(days_ago, dtype=float), table=table,
            dtc_days={c: np.asarray(v, dtype=float) for c, v in dtc_days.items()},
            recent=table[days_ago.index(0)].copy(),
            active_now=active, age_years=_age_from(req, ref),
        )
        return h, ref

    # ------------------------------------------------------------------ inference

    def analyze(self, req: DiagnoseRequest, code_title=lambda c: None) -> ModelAnalysis | None:
        built = self.build_history(req)
        if built is None:
            return None
        h, ref = built
        x = extract(h)[None, :]

        proba = self.models["cause"].predict_proba(x)[0]
        model_classes = [self.classes[i] for i in self.models["cause"].classes_]
        order = np.argsort(-proba)
        top_id = model_classes[order[0]]
        top_p = min(float(proba[order[0]]), MAX_CONFIDENCE)
        cause = BY_ID[top_id]
        healthy = top_id == "healthy"

        fault_sev = 0.0 if healthy else float(np.clip(self.models["severity"].predict(x)[0], 0, 1))
        onset_days = None if healthy else float(max(0.0, np.expm1(self.models["onset"].predict(x)[0])))
        ttc = None
        if not healthy and cause.can_become_critical:
            ttc = float(max(0.0, np.expm1(self.models["ttc"].predict(x)[0])))
        risks = risk_30d(dict(zip(model_classes, map(float, proba))), fault_sev, ttc, h.age_years)

        ms = metric_summary(h)
        history_days = int(len(h.days_ago))
        span = int(h.days_ago.max()) if history_days else 0

        alternatives = [
            CauseScore(id=model_classes[i], title=BY_ID[model_classes[i]].title,
                       system=BY_ID[model_classes[i]].system, confidence=round(float(proba[i]), 3))
            for i in order[1:4] if proba[i] >= MIN_ALT_CONFIDENCE
        ]
        evidence = self._evidence(cause, h, ms, code_title)
        onset = self._onset(cause, h, ref, onset_days, span, code_title)
        prognosis = self._prognosis(cause, fault_sev, ttc, risks, ms)
        severity = severity_for(cause, fault_sev, ttc)

        actions = list(cause.actions)
        if not healthy and top_p < LOW_CONFIDENCE and alternatives:
            actions.append(f"The data also fits {alternatives[0].title.lower()}; "
                           "have both checked if the first fix does not cure it.")

        return ModelAnalysis(
            modelVersion=self.version,
            rootCause=RootCauseResult(
                id=cause.id, title=cause.title, system=cause.system, confidence=round(top_p, 3),
                mechanism=cause.mechanism, contributing=list(cause.contributing), evidence=evidence),
            alternatives=alternatives,
            severity=severity,
            faultProgress=round(fault_sev, 2),
            lowConfidence=top_p < LOW_CONFIDENCE,
            onset=onset,
            actions=actions,
            prognosis=prognosis,
            historyDays=history_days,
            disclaimer=DISCLAIMER,
        )

    # ------------------------------------------------------------------ explanation helpers

    def _ref(self, metric: str):
        return self.reference.get(f"{metric}__now") or self.reference.get(f"{metric}__recent")

    @staticmethod
    def _current(ms: dict, metric: str) -> float:
        v = ms[metric]["now"]
        return v if not math.isnan(v) else ms[metric]["recent"]

    def _evidence(self, cause, h: VehicleHistory, ms: dict, code_title) -> list[str]:
        out = []
        for m in cause.key_metrics:
            v, ref = self._current(ms, m), self._ref(m)
            if ref is None or math.isnan(v):
                continue
            z = (v - ref["median"]) / ref["scale"]
            if abs(z) < 2.5:
                continue
            label = METRICS[m][0]
            text = f"{label[0].upper()}{label[1:]} is {_fmt(m, v)} on recent drives (a healthy engine sits around {_fmt(m, ref['median'])})"
            base = ms[m]["baseline"]
            if not math.isnan(base) and abs(v - base) > 2 * ref["scale"]:
                text += f", {'up' if v > base else 'down'} from {_fmt(m, base)} two or more weeks ago"
            out.append(text + ".")

        codes = [c for c in cause.related_dtcs if c in h.dtc_days] or \
                ([c for c in h.dtc_days] if cause.id == "healthy" else [])
        for c in codes[:4]:
            days = h.dtc_days[c]
            d30 = int(np.unique(days[days <= 30]).size)
            title = code_title(c)
            name = f"{c} ({title})" if title else c
            status = "active now" if c in h.active_now else "not active now (it may have been cleared)"
            if cause.id == "healthy":
                out.append(f"{name} was last reported {int(days.min())} days ago and is {status}; "
                           "the readings no longer show the fault.")
            else:
                out.append(f"{name} reported on {d30} of the last 30 days, first seen {int(days.max())} days ago, {status}.")
        if not out and cause.id != "healthy":
            out.append("The pattern across readings and fault-code history matches this fault more than any other.")
        return out

    @staticmethod
    def _onset(cause, h: VehicleHistory, ref: date, onset_days, span: int, code_title) -> Onset:
        first_code, first_code_ago = None, None
        for c in cause.related_dtcs:
            if c in h.dtc_days:
                ago = float(h.dtc_days[c].max())
                if first_code_ago is None or ago > first_code_ago:
                    first_code, first_code_ago = c, ago
        if onset_days is None:
            return Onset(description="No developing fault, so there is no start date.")
        # the first code can only appear after the fault started
        if first_code_ago is not None:
            onset_days = max(onset_days, first_code_ago)
        before = onset_days > span + 3
        est = ref - timedelta(days=round(onset_days))
        if before:
            desc = (f"It started before the recorded history (more than {span} days ago); "
                    f"the model estimates about {onset_days:.0f} days ago.")
        elif onset_days < 1.5:
            desc = "It appears to have started within the last day or two."
        else:
            desc = f"It most likely started around {est.isoformat()} (about {onset_days:.0f} days ago)."
        if first_code:
            title = code_title(first_code)
            first_date = ref - timedelta(days=int(first_code_ago))
            desc += (f" The first related fault code, {first_code}{f' ({title})' if title else ''}, "
                     f"appeared on {first_date.isoformat()}.")
            if onset_days - first_code_ago > 5:
                desc += " The readings were already drifting before that code was set."
        return Onset(
            estimatedDate=est, daysAgo=round(onset_days, 1), beforeHistory=before, firstCode=first_code,
            firstCodeDate=(ref - timedelta(days=int(first_code_ago))) if first_code else None,
            description=desc,
        )

    def _prognosis(self, cause, fault_sev: float, ttc, risks: dict, ms: dict) -> Prognosis:
        shown = sorted(((p, s) for s, p in risks.items() if p >= MIN_RISK_TO_SHOW), reverse=True)[:4]
        risk_items = [RiskItem(system=s, title=SYSTEMS[s], probability=round(p, 3), horizonDays=30) for p, s in shown]

        if cause.id == "healthy":
            outlook = ("No fault is developing. Keep to the service schedule; the model will flag new trends "
                       "as more history is recorded.")
        elif ttc is not None and ttc < 1:
            outlook = f"This is already at the critical stage: keep driving and {cause.critical_note}."
        elif ttc is not None and ttc <= 120:
            when = "within a few days" if ttc < 5 else f"in roughly {ttc:.0f} days" if ttc < 21 else \
                f"in about {ttc / 7:.0f} weeks"
            outlook = f"If it is not fixed, expect it to reach the point where {cause.critical_note} {when}."
        elif cause.can_become_critical:
            outlook = f"It is developing slowly; repair it at the next service before {cause.critical_note}."
        else:
            outlook = "This is unlikely to leave you stranded, but it will get worse and cost more if left."
        if risk_items and cause.id != "healthy":
            top = risk_items[0]
            outlook += f" Biggest risk in the next 30 days: {top.title.lower()} ({top.probability:.0%})."

        trends = []
        for m in (cause.key_metrics or []):
            if m not in DANGER:
                continue
            direction, limit, meaning = DANGER[m]
            slope, v, ref = ms[m]["slope"], self._current(ms, m), self._ref(m)
            if math.isnan(slope) or math.isnan(v) or ref is None:
                continue
            if slope * direction <= 0 or abs(slope) * 21 < 1.5 * ref["scale"]:
                continue
            label = METRICS[m][0]
            if (limit - v) * direction <= 0:
                trends.append(f"{label[0].upper()}{label[1:]} is already in {meaning} and still "
                              f"{'rising' if direction > 0 else 'falling'} ({slope:+.1f} per day).")
                continue
            days = (limit - v) / slope
            if 0 < days <= 120:
                trends.append(f"{label[0].upper()}{label[1:]} is {'rising' if slope > 0 else 'falling'} by about "
                              f"{abs(slope):.1f} {METRICS[m][1]} per day; at this rate it reaches {meaning} "
                              f"in about {days:.0f} days.")
        return Prognosis(
            outlook=outlook,
            daysToCritical=round(ttc, 1) if ttc is not None and ttc < 365 else None,
            criticalMeaning=cause.critical_note or None,
            risks=risk_items, trends=trends,
        )

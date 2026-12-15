"""
Connects what the driver says happened with what the car's data shows.

For each part the incident puts at risk, it looks at the readings and fault codes from before and after
the incident date: "coolant at idle went from 91 °C before the crash to 108 °C after it" makes radiator
or fan damage likely; nothing changing means "no sign yet"; parts the OBD port cannot see are listed
as things to inspect by hand.
"""
import math
from datetime import date, timedelta

import numpy as np

from ..schemas import IncidentAnalysis, PartFinding
from .features import METRIC_NAMES, METRICS, PERCENT_METRICS, VehicleHistory, derive_metrics
from .incident_text import IncidentText, understand
from .incidents import INCIDENTS, PARTS, Check, Part

LIKELY, PRE_EXISTING, NO_SIGN, INSPECT = "likely_damaged", "pre_existing", "no_sign", "inspect"
MAX_PARTS = 7


def _fmt(metric: str, v: float) -> str:
    unit = METRICS[metric][1]
    if metric in PERCENT_METRICS:
        return f"{v:.1f}%"
    if unit in ("ratio", "rpm per km/h"):
        return f"{v:.1f}"
    return f"{v:.0f} {unit}" if unit != "%" else f"{v:.0f}%"


class _Window:
    """Readings and codes split at the incident day."""

    def __init__(self, h: VehicleHistory | None, incident_ago: int | None):
        self.h = h
        self.ago = incident_ago
        if h is None or len(h.days_ago) == 0:
            self.metrics = np.empty((0, len(METRIC_NAMES)))
            self.days = np.empty(0)
            return
        self.metrics = derive_metrics(h.table)
        self.days = h.days_ago

    def before_after(self, metric: str) -> tuple[float, float]:
        if len(self.days) == 0:
            return math.nan, math.nan
        col = self.metrics[:, METRIC_NAMES.index(metric)]
        if self.ago is None:  # no date given: compare the last few days with the older baseline
            before_mask, after_mask = self.days >= 14, self.days <= 3
        else:
            before_mask, after_mask = self.days > self.ago, self.days <= self.ago
        before = col[before_mask & ~np.isnan(col)]
        after = col[after_mask & ~np.isnan(col)]
        return (float(np.median(before)) if before.size else math.nan,
                float(np.mean(after)) if after.size else math.nan)

    def codes_since(self) -> dict[str, int]:
        """code -> days ago it first appeared, for codes reported on or after the incident day."""
        if self.h is None:
            return {}
        out = {}
        for code, days in self.h.dtc_days.items():
            days = np.asarray(days)
            recent = days[days <= self.ago] if self.ago is not None else days[days <= 14]
            if recent.size:
                out[code] = int(recent.max())
        return out

    def codes_before(self) -> set[str]:
        if self.h is None or self.ago is None:
            return set()
        return {c for c, d in self.h.dtc_days.items() if (np.asarray(d) > self.ago).any()}


NEW, PRE = "new", "pre"


def _run_check(c: Check, w: _Window, when: str) -> tuple[str, str] | None:
    """(NEW or PRE, evidence sentence) when the check fires, else None.

    NEW: the change appeared after the incident. PRE: the same problem was already in the data before it,
    so the incident did not cause it.
    """
    if c.kind in ("rise", "drop"):
        before, after = w.before_after(c.metric)
        if math.isnan(after):
            return None
        sign = 1 if c.kind == "rise" else -1
        label = METRICS[c.metric][0]
        label = label[0].upper() + label[1:]
        if not math.isnan(before) and (after - before) * sign >= c.delta:
            return NEW, (f"{label} went from {_fmt(c.metric, before)} before {when} "
                         f"to {_fmt(c.metric, after)} after it.")
        if c.limit is not None and (after - c.limit) * sign >= 0:
            if math.isnan(before):
                return NEW, (f"{label} is {_fmt(c.metric, after)} now, which is not normal "
                             f"(there is no data from before {when} to compare with).")
            if (before - c.limit) * sign >= 0:
                return PRE, (f"{label} is {_fmt(c.metric, after)}, but it was already {_fmt(c.metric, before)} "
                             f"before {when}, so this problem was there before.")
        return None
    since = w.codes_since()
    before = w.codes_before()
    if c.kind == "new_codes":
        new = [code for code in since if code not in before]
        return ((NEW, f"{len(new)} fault codes appeared that were never reported before {when}: "
                      f"{', '.join(sorted(new)[:5])}.") if len(new) >= c.delta else None)
    if c.kind == "dtc":
        hits = [code for code in c.codes if code in since]
    else:  # dtc_prefix
        hits = [code for code in since if code.startswith(c.codes)]
    new = [code for code in hits if code not in before]
    old = [code for code in hits if code in before]
    if new:
        return NEW, f"Fault code{'s' if len(new) > 1 else ''} {', '.join(new)} first reported after {when}."
    if old:
        return PRE, (f"Fault code{'s' if len(old) > 1 else ''} {', '.join(old)} reported now, but "
                     f"{'they were' if len(old) > 1 else 'it was'} already reported before {when}.")
    return None


def _assess(part: Part, w: _Window, when: str, has_data: bool) -> PartFinding:
    results = [r for c in part.checks if (r := _run_check(c, w, when))]
    new = [text for kind, text in results if kind == NEW]
    pre = [text for kind, text in results if kind == PRE]
    evidence = new or pre
    if new:
        status = LIKELY
    elif pre:
        status = PRE_EXISTING
    elif part.checks and has_data:
        status = NO_SIGN
    else:
        status = INSPECT
    return PartFinding(id=part.id, name=part.name, status=status, why=part.why, evidence=evidence,
                       inspect=part.inspect, critical=part.critical, relatedCauses=list(part.causes))


def analyze(question: str | None, h: VehicleHistory | None, ref: date,
            model_cause: str | None = None) -> IncidentAnalysis | None:
    it = understand(question, ref)
    if it is None:
        return None
    return analyze_incident(it, h, ref, model_cause)


def analyze_incident(it: IncidentText, h: VehicleHistory | None, ref: date,
                     model_cause: str | None = None) -> IncidentAnalysis:
    inc = INCIDENTS[it.type]
    zone = it.zone if it.zone in inc.parts else "any"
    if zone == "any" and "any" not in inc.parts:
        zone = next(iter(inc.parts))
    part_ids = list(inc.parts[zone])
    if it.severity == "severe":
        part_ids += [p for p in inc.severe_parts if p not in part_ids]

    incident_date = ref - timedelta(days=it.days_ago) if it.days_ago is not None else None
    what = inc.description.get(zone, inc.title.lower())
    when = {"collision": "the crash", "underbody_strike": "the hit", "flood": "the flood",
            "overheat_event": "it overheated", "bad_fuel": "the refuel", "ran_out_of_fuel": "it ran dry",
            "battery_jump": "the jump start", "long_storage": "it was parked", "recent_service": "the work"}[it.type]

    w = _Window(h, it.days_ago)
    has_data = h is not None and len(h.days_ago) > 0
    findings = [_assess(PARTS[p], w, when, has_data) for p in part_ids]
    order = {LIKELY: 0, PRE_EXISTING: 1, INSPECT: 2, NO_SIGN: 3}
    findings.sort(key=lambda f: (order[f.status], not f.critical))
    findings = findings[:MAX_PARTS] if len(findings) > MAX_PARTS else findings
    likely = [f for f in findings if f.status == LIKELY]
    pre = [f for f in findings if f.status == PRE_EXISTING]

    # severity of the situation, not of the crash itself
    if any(f.critical for f in likely):
        severity = "HIGH"
    elif likely or it.severity == "severe" or it.airbags:
        severity = "MEDIUM"
    else:
        severity = "LOW"

    # summary, in the order a mechanic would explain it
    parts = [f"You described {what}"
             + (f" on {incident_date.strftime('%A %d %B')}" if incident_date and it.days_ago > 1
                else " yesterday" if it.days_ago == 1 else " today" if it.days_ago == 0 else "")
             + (" (a hard one: airbags went off)" if it.airbags else
                " (sounds like a hard hit)" if it.severity == "severe" else
                " (sounds minor)" if it.severity == "minor" else "") + "."]
    if it.type == "collision" and it.zone_assumed:
        parts.append("I've assumed the front took the hit because you drove into something; tell me if it was another side.")
    if it.type == "collision" and zone == "any":
        parts.append("You didn't say which side was hit, so I've checked the parts most often damaged.")
    at_risk = ", ".join(f.name.lower() for f in findings[:4])
    parts.append(f"That kind of event puts these at risk first: {at_risk}.")
    if likely:
        top = likely[0]
        parts.append(f"The data points to the {top.name.lower()}: {top.evidence[0]}")
        if model_cause and model_cause in top.relatedCauses:
            parts.append("That also matches the AI model's root-cause finding from the readings, "
                         f"so the {top.name.lower()} was most likely damaged in {what}.")
        if len(likely) > 1:
            parts.append("Also showing signs: " + ", ".join(f.name.lower() for f in likely[1:3]) + ".")
    elif has_data and not pre:
        parts.append(f"So far nothing in the readings has changed since {when}, which is a good sign, "
                     "but the parts listed below can't all be seen through the OBD port; inspect them by eye.")
    elif has_data:
        parts.append(f"Nothing in the readings points to new damage from {when}.")
    if pre:
        names = ", ".join(f.name.lower() for f in pre[:2])
        parts.append(f"Note: the problem showing on the {names} was already in the data before {when}, "
                     f"so {what} did not cause it; it needs fixing in its own right.")
    else:
        parts.append("There is not enough recorded data yet to check those parts, so inspect them by eye.")

    return IncidentAnalysis(
        type=it.type, title=inc.title, confidence=it.confidence, zone=None if zone == "any" else zone,
        zoneAssumed=it.zone_assumed, impactSeverity=it.severity, airbagsDeployed=it.airbags,
        occurredOn=incident_date, daysAgo=it.days_ago, severity=severity, summary=" ".join(parts),
        parts=findings, safety=list(inc.safety),
        followUps=[q for q in inc.follow_ups
                   if not (it.zone and "Which part" in q) and not (it.airbags and "airbags" in q)],
    )

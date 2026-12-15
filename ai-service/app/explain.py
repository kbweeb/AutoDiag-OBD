"""
Writes the diagnosis in plain language, the way a mechanic would explain it, from what the models found.

Order: what is wrong and how sure we are -> how it happened -> what in this car's data shows it ->
when it started -> what happens if it is left -> how urgent it is. Every sentence comes from a finding
(incident analysis, trained model, knowledge base or live readings), so nothing is invented, and the
whole thing runs locally in microseconds.
"""
from .knowledge import KnowledgeBase
from .schemas import IncidentAnalysis, KnowledgeEntry, ModelAnalysis

VERDICT = {
    "CRITICAL": "This needs attention now: continuing to drive could damage the engine or leave you stranded.",
    "HIGH": "Get this checked soon, before any long trip.",
    "MEDIUM": "It is safe to drive carefully for now, but book a check.",
    "LOW": "It is a minor issue; have it fixed at the next service.",
}
CONFIDENCE_WORDS = [(0.85, "very likely"), (0.6, "likely"), (0.4, "possibly"), (0.0, "one possibility")]
MAX_EVIDENCE = 2


def _confidence(p: float) -> str:
    return next(word for limit, word in CONFIDENCE_WORDS if p >= limit)


def _lower_first(s: str) -> str:
    return s[:1].lower() + s[1:] if s else s


def _first_sentence(s: str) -> str:
    end = s.find(". ")
    return s if end < 0 else s[: end + 1]


def write(vehicle: str, severity: str, incident: IncidentAnalysis | None, analysis: ModelAnalysis | None,
          kb_primary: list[KnowledgeEntry], notes: list[str], unknown_codes: list[str]) -> str:
    out: list[str] = []
    evidence: list[str] = []
    model_fault = analysis is not None and analysis.rootCause.id != "healthy"

    # 1. what happened to the car, in the driver's terms
    if incident is not None:
        out.append(_first_sentence(incident.summary))
        damaged = [p for p in incident.parts if p.status == "likely_damaged"]
        pre = [p for p in incident.parts if p.status == "pre_existing"]
        if damaged:
            top = damaged[0]
            out.append(f"The {top.name.lower()} {'was' if top.critical else 'may have been'} damaged in it: "
                       f"{_lower_first(top.why)}")
            evidence += top.evidence[:1]
            if len(damaged) > 1:
                out.append("Also showing signs of damage: "
                           + ", ".join(p.name.lower() for p in damaged[1:3]) + ".")
        elif pre:
            out.append(f"The {pre[0].name.lower()} problem was already in the data before it, "
                       "so the incident did not cause it, but it still needs fixing.")
        else:
            out.append("Nothing in the readings shows damage from it yet; "
                       "the parts listed below should still be checked by eye.")

    # 2. the trained model's root cause and how it happens
    if model_fault:
        rc = analysis.rootCause
        lead = "The readings also point to" if incident is not None else "Most likely cause:"
        out.append(f"{lead} {_lower_first(rc.title) if incident is not None else rc.title} "
                   f"({_confidence(rc.confidence)}, {rc.confidence:.0%}).")
        if incident is None:
            out.append(rc.mechanism)
        evidence += rc.evidence[:MAX_EVIDENCE]
    elif not incident:
        codes = [e for e in kb_primary if e.type == "dtc"]
        if codes:
            listed = "; ".join(f"{e.code} ({e.title})" for e in codes[:3])
            out.append(f"{vehicle} is reporting {listed}.")
            out.append(codes[0].description)
        for code in unknown_codes[:2]:
            out.append(KnowledgeBase.describe_unknown(code))
        symptoms = [e for e in kb_primary if e.type == "symptom"]
        if symptoms and not codes:
            out.append(symptoms[0].description)

    # 3. what in this car's data shows it
    seen = set()
    shown = [e for e in evidence if not (e in seen or seen.add(e))][:MAX_EVIDENCE]
    if shown:
        out.append("What the data shows: " + " ".join(shown))
    elif notes:
        out.append("Live data: " + "; ".join(notes) + ".")

    # 4. when it started and 5. what happens next
    if model_fault:
        if analysis.onset.description and not analysis.onset.description.startswith("No developing"):
            out.append(_first_sentence(analysis.onset.description))
        out.append(analysis.prognosis.outlook)

    if not out:
        healthy_note = (f" The trained model also checked {analysis.historyDays} days of history and found no developing fault."
                        if analysis is not None and analysis.historyDays > 1 else "")
        return (f"No fault codes or abnormal readings found for {vehicle}. "
                f"Everything the adapter reports is within normal range.{healthy_note}")

    # 6. urgency
    if severity in VERDICT:
        out.append(VERDICT[severity])
    return " ".join(s.strip() for s in out if s.strip())

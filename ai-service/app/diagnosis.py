"""
Retrieval-augmented diagnosis:
  1. exact lookup of every reported fault code,
  2. symptom entries for rule-engine alerts (overheat, high rpm, low fuel...),
  3. semantic search (in-memory NumPy) for anything else (driver's question, unusual readings),
  4. the trained model (app/ml) for root cause, onset and prognosis from readings + history,
  5. the driver's own account (a crash, flood, bad fuel...) checked against the before/after data,
  6. write the answer in plain language from all of the above (app/explain.py, no external services),
  7. RAG: the fine-tuned retriever (app/rag) finds passages for these findings and the fine-tuned writer
     drafts its own version in the background (GET /writeup/{id}); app/explain.py's answer is always returned.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from . import config, explain
from .ml import incident_analyzer
from .ml.predictor import Predictor
from .rag import prompt as rag_prompt
from .knowledge import KnowledgeBase
from .schemas import (DiagnoseRequest, DiagnoseResponse, IncidentAnalysis, KnowledgeEntry, ModelAnalysis,
                      Reference)

SEVERITY_ORDER = ["OK", "LOW", "MEDIUM", "HIGH", "CRITICAL"]
ALERT_TO_SEVERITY = {"INFO": "LOW", "WARNING": "MEDIUM", "CRITICAL": "CRITICAL"}
ALERT_TO_SYMPTOM = {
    "COOLANT_HIGH": "SYM-OVERHEAT",
    "COOLANT_CRITICAL": "SYM-OVERHEAT",
    "RPM_HIGH": "SYM-HIGHRPM",
    "FUEL_LOW": "SYM-LOWFUEL",
    "IDLE_ROUGH": "P0506",
}
MIN_SEMANTIC_SCORE = 0.2
log = logging.getLogger(__name__)


@dataclass
class Findings:
    vehicle: str
    severity: str
    incident: IncidentAnalysis | None
    analysis: ModelAnalysis | None
    kb_primary: list[KnowledgeEntry]
    notes: list[str]
    unknown_codes: list[str]
    dtcs: list[str]
    question: str | None


def _max_sev(a: str, b: str) -> str:
    return a if SEVERITY_ORDER.index(a) >= SEVERITY_ORDER.index(b) else b


def _dedupe(items: list[str], limit: int) -> list[str]:
    seen, out = set(), []
    for item in items:
        key = item.lower()
        if key not in seen:
            seen.add(key)
            out.append(item)
        if len(out) >= limit:
            break
    return out


def _interleave(lists: list[list[str]]) -> list[str]:
    """Round-robin merge so every problem gets its top causes/actions listed."""
    out = []
    for i in range(max((len(x) for x in lists), default=0)):
        out += [x[i] for x in lists if i < len(x)]
    return out


def _reading_notes(req: DiagnoseRequest) -> list[str]:
    """Plain-language observations about the live readings, used for search and in the summary."""
    t = req.telemetry
    if t is None:
        return []
    notes = []
    if t.coolantTempC >= 100:
        notes.append(f"coolant temperature is high at {t.coolantTempC:.0f} °C (engine overheating)")
    elif 0 < t.coolantTempC < 70 and t.speedKph > 20:
        notes.append(f"coolant temperature is low at {t.coolantTempC:.0f} °C while driving (thermostat)")
    if t.rpm >= 4000:
        notes.append(f"engine speed is high at {t.rpm:.0f} rpm")
    if t.engineLoadPct >= 80 and t.speedKph < 20:
        notes.append(f"engine load is high ({t.engineLoadPct:.0f}%) at low speed")
    if t.fuelLevelPct <= 12:
        notes.append(f"fuel is low at {t.fuelLevelPct:.0f}%")
    return notes


class DiagnosisEngine:
    def __init__(self, kb: KnowledgeBase, predictor=None, retriever=None, writer=None):
        self.kb = kb
        self.predictor = predictor
        self.retriever = retriever  # app.rag.retriever.Retriever (fine-tuned), optional
        self.writer = writer        # app.rag.writer.WriterQueue (fine-tuned), optional

    def _code_title(self, code: str) -> str | None:
        entry = self.kb.get(code)
        return entry.title if entry else None

    def diagnose(self, req: DiagnoseRequest) -> DiagnoseResponse:
        return self.run(req)[0]

    def run(self, req: DiagnoseRequest) -> tuple[DiagnoseResponse, Findings]:
        """The diagnosis plus the findings it was written from (used by the RAG writer and its training)."""
        dtcs = _dedupe(
            [c.strip().upper() for c in (req.dtcs or []) + (req.telemetry.dtcs if req.telemetry else []) if c.strip()],
            20,
        )
        matched: dict[str, tuple[KnowledgeEntry, float]] = {}
        unknown_codes: list[str] = []
        severity = "OK"

        # 1. exact fault-code lookups
        for code in dtcs:
            entry = self.kb.get(code)
            if entry:
                matched[entry.code] = (entry, 1.0)
            else:
                unknown_codes.append(code)
                severity = _max_sev(severity, "MEDIUM")

        # 2. rule-engine alerts -> symptom entries
        for alert in req.alerts:
            severity = _max_sev(severity, ALERT_TO_SEVERITY.get(alert.severity.upper(), "MEDIUM"))
            sym = ALERT_TO_SYMPTOM.get(alert.code)
            if sym and sym not in matched and (entry := self.kb.get(sym)):
                matched[sym] = (entry, 0.9)

        # 3. semantic search on the question + reading notes
        notes = _reading_notes(req)
        query = " ".join(filter(None, [req.question, *notes, *(a.message or "" for a in req.alerts)]))
        for entry, score in self.kb.search(query, limit=config.TOP_K):
            if score >= MIN_SEMANTIC_SCORE and entry.code not in matched:
                matched[entry.code] = (entry, round(score, 3))

        # exact DTC/alert matches decide severity; search hits only add context
        for entry, score in matched.values():
            if score >= 0.9:
                severity = _max_sev(severity, entry.severity)

        ranked = sorted(matched.values(), key=lambda m: -m[1])
        primary = [e for e, s in ranked if s >= 0.9] or [e for e, _ in ranked[:2]]

        causes = _dedupe(_interleave([e.causes for e in primary]), 6)
        actions = []
        if severity == "CRITICAL":
            actions.append("Reduce speed and stop somewhere safe as soon as possible; avoid hard acceleration.")
        actions += _interleave([e.actions for e in primary])
        if unknown_codes:
            actions.append(f"Look up {', '.join(unknown_codes)} for your exact make and model, or ask a mechanic.")
        if severity in ("HIGH", "CRITICAL"):
            actions.append("Have a qualified mechanic inspect the vehicle before long trips.")
        actions = _dedupe(actions, 7)

        references = [Reference(code=e.code, title=e.title, score=s) for e, s in ranked]
        source = "knowledge-base"

        # 4. trained model: root cause, onset and prognosis from readings + history
        analysis = None
        if self.predictor is not None:
            try:
                analysis = self.predictor.analyze(req, self._code_title)
            except Exception as exc:  # a model problem must never break the diagnosis
                log.exception("Model analysis failed: %s", exc)
        if analysis is not None:
            source = "model+knowledge-base"
            severity = _max_sev(severity, analysis.severity)  # never downgrade a rule/KB finding
            rc = analysis.rootCause
            if rc.id != "healthy":
                causes = _dedupe([f"{rc.title} ({rc.confidence:.0%})"]
                                 + [f"{a.title} ({a.confidence:.0%})" for a in analysis.alternatives]
                                 + causes, 8)
                actions = _dedupe(analysis.actions + actions, 9)

        # 5. what the driver says happened, checked against the readings before and after it
        incident = None
        if req.question:
            try:
                built = Predictor.build_history(req, min_samples=1)
                h, ref = built if built else (None, datetime.now(timezone.utc).date())
                incident = incident_analyzer.analyze(
                    req.question, h, ref, analysis.rootCause.id if analysis else None)
            except Exception as exc:
                log.exception("Incident analysis failed: %s", exc)
        if incident is not None:
            source = "incident+" + source
            severity = _max_sev(severity, incident.severity)
            likely = [p for p in incident.parts if p.status == "likely_damaged"]
            causes = _dedupe([f"{p.name}: damaged in the {incident.title.lower()}" for p in likely] + causes, 9)
            to_check = [p.inspect for p in incident.parts if p.status != "no_sign"][:4]
            actions = _dedupe(incident.safety + to_check + actions, 10)

        # 6. one plain-language explanation from everything above
        vehicle = req.vehicleDescription or req.vehicleId
        summary = explain.write(vehicle, severity, incident, analysis, primary, notes, unknown_codes)
        found = Findings(vehicle, severity, incident, analysis, primary, notes, unknown_codes, dtcs, req.question)

        # 7. RAG: retrieve passages for these findings; the fine-tuned writer drafts its version in the background
        passages, writeup_id = [], None
        if self.retriever is not None:
            try:
                q = rag_prompt.retrieval_query(req.question, analysis, dtcs, notes, incident)
                passages = self.retriever.search(q, k=3)
                if self.writer is not None:
                    writeup_id = self.writer.submit(rag_prompt.build(
                        vehicle, severity, incident, analysis, primary, notes, unknown_codes,
                        [d for d, _ in passages]))
            except Exception as exc:
                log.exception("RAG step failed: %s", exc)

        return DiagnoseResponse(
            vehicleId=req.vehicleId,
            severity=severity,
            summary=summary,
            likelyCauses=causes,
            recommendedActions=actions,
            references=references,
            source=source,
            generatedAt=datetime.now(timezone.utc),
            analysis=analysis,
            incident=incident,
            writeupId=writeup_id,
            passages=[Reference(code=d.id, title=d.title, score=round(sc, 3)) for d, sc in passages],
        ), found

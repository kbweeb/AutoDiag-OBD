"""
The prompt the fine-tuned writer sees: the findings of this diagnosis plus the passages the retriever found.

Training (training/make_data.py) and the running service build it with this one function, so the model is
always asked in exactly the format it was trained on. Everything the writer may say is in here; the
grounding check in writer.py rejects an answer that brings in numbers or fault codes that are not.
"""
from ..schemas import IncidentAnalysis, KnowledgeEntry, ModelAnalysis
from .corpus import Doc

PROMPT_HEAD = "### Findings\n"
PROMPT_TAIL = "### Explanation\n"
MAX_PASSAGE_CHARS = 170
MAX_LINE_CHARS = 200


def _clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[: s.rfind(" ", 0, n)] + "…"


def build(vehicle: str, severity: str, incident: IncidentAnalysis | None, analysis: ModelAnalysis | None,
          kb_primary: list[KnowledgeEntry], notes: list[str], unknown_codes: list[str],
          passages: list[Doc]) -> str:
    lines = [f"Vehicle: {vehicle}", f"Severity: {severity}"]
    if incident is not None:
        lines.append(f"Incident: {_clip(incident.summary, MAX_LINE_CHARS)}")
        for p in [p for p in incident.parts if p.status in ("likely_damaged", "pre_existing")][:2]:
            ev = f" Data: {p.evidence[0]}" if p.evidence else ""
            lines.append(_clip(f"Part: {p.name} [{p.status}] {p.why}{ev}", MAX_LINE_CHARS))
    if analysis is not None and analysis.rootCause.id != "healthy":
        rc = analysis.rootCause
        lines.append(_clip(f"Cause: {rc.title} ({rc.confidence:.0%}). {rc.mechanism}", MAX_LINE_CHARS))
        for e in rc.evidence[:2]:
            lines.append(_clip(f"Evidence: {e}", MAX_LINE_CHARS))
        if analysis.onset.description:
            lines.append(f"Onset: {analysis.onset.description.split('. ')[0].rstrip('.')}.")
        lines.append(f"Outlook: {analysis.prognosis.outlook}")
    elif analysis is not None:
        lines.append(f"Model: no developing fault in {analysis.historyDays} days of history.")
    for e in kb_primary[:3]:
        lines.append(f"Code: {e.code} {e.title}")
    for c in unknown_codes[:2]:
        lines.append(f"Unknown code: {c}")
    if notes:
        lines.append("Live: " + "; ".join(notes))
    for d in passages:
        lines.append(f"Reference: {_clip(d.text, MAX_PASSAGE_CHARS)}")
    return PROMPT_HEAD + "\n".join(lines) + "\n" + PROMPT_TAIL


def retrieval_query(question: str | None, analysis: ModelAnalysis | None, codes: list[str], notes: list[str],
                    incident: IncidentAnalysis | None) -> str:
    parts = [question or ""]
    if analysis is not None and analysis.rootCause.id != "healthy":
        parts.append(analysis.rootCause.title)
    if incident is not None:
        parts += [p.name for p in incident.parts if p.status == "likely_damaged"][:2]
    return " ".join(filter(None, parts + codes[:3] + notes))

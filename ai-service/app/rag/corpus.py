"""
The documents the RAG retriever searches: everything the service already knows, as plain passages.

  * fault-code and symptom entries (data/dtc_knowledge.json)
  * root causes the trained model can name (app/ml/catalog.py): mechanism, usual causes, what to do
  * parts an incident can damage (app/ml/incidents.py): why they are at risk, what to inspect

The same function builds the corpus for training (training/) and at runtime, so the fine-tuned
retriever always searches exactly the passages it was trained on.
"""
from dataclasses import dataclass

from ..ml.catalog import CAUSES
from ..ml.incidents import PARTS
from ..schemas import KnowledgeEntry


@dataclass(frozen=True)
class Doc:
    id: str       # "P0301", "cause:vacuum_leak", "part:radiator"
    kind: str     # "dtc", "symptom", "cause", "part"
    title: str
    text: str     # what gets embedded and shown to the writer


def _kb_doc(e: KnowledgeEntry) -> Doc:
    text = (f"{e.code} {e.title}. {e.description} Symptoms: {'; '.join(e.symptoms)}. "
            f"Usual causes: {'; '.join(e.causes)}. What to do: {'; '.join(e.actions[:3])}.")
    return Doc(e.code, e.type, e.title, text)


def build(entries: list[KnowledgeEntry]) -> list[Doc]:
    docs = [_kb_doc(e) for e in entries]
    for c in CAUSES:
        if c.id == "healthy":
            continue
        parts = [f"{c.title} ({c.system.lower()}). {c.mechanism}"]
        if c.contributing:
            parts.append("Usually caused by: " + "; ".join(c.contributing) + ".")
        if c.related_dtcs:
            parts.append("Related codes: " + ", ".join(c.related_dtcs) + ".")
        parts.append("What to do: " + " ".join(c.actions[:2]))
        docs.append(Doc(f"cause:{c.id}", "cause", c.title, " ".join(parts)))
    for p in PARTS.values():
        docs.append(Doc(f"part:{p.id}", "part", p.name, f"{p.name}. {p.why} Inspect: {p.inspect}"))
    return docs

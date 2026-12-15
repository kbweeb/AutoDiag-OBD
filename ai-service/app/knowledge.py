"""
Loads the DTC / symptom knowledge base and searches it.

Search is a cosine-similarity lookup over an in-memory NumPy matrix of entry embeddings. For a knowledge
base of tens to a few thousand entries this is exact, needs no database, and takes microseconds.
"""
import json
import logging
from pathlib import Path

import numpy as np

from .schemas import KnowledgeEntry

log = logging.getLogger(__name__)

DTC_SYSTEMS = {
    "P": "powertrain (engine and transmission)",
    "B": "body (airbags, lighting, comfort systems)",
    "C": "chassis (ABS, steering, suspension)",
    "U": "network/communication between control modules",
}


def load_entries(path: Path) -> list[KnowledgeEntry]:
    with open(path, encoding="utf-8") as f:
        return [KnowledgeEntry(**item) for item in json.load(f)]


class KnowledgeBase:
    def __init__(self, entries: list[KnowledgeEntry], embedder):
        self.entries = {e.code.upper(): e for e in entries}
        self.embedder = embedder
        self._codes = list(self.entries)
        # one unit-length row per entry, so a dot product is the cosine similarity
        self._matrix = np.asarray([embedder.embed(e.as_text()) for e in self.entries.values()], dtype=np.float32)
        log.info("Indexed %d knowledge entries (%d-dim vectors, %.0f KB)",
                 len(self._codes), self._matrix.shape[1], self._matrix.nbytes / 1024)

    def get(self, code: str) -> KnowledgeEntry | None:
        return self.entries.get(code.strip().upper())

    def search(self, text: str, limit: int = 4) -> list[tuple[KnowledgeEntry, float]]:
        if not text.strip() or len(self._codes) == 0:
            return []
        scores = self._matrix @ np.asarray(self.embedder.embed(text), dtype=np.float32)
        top = np.argsort(-scores)[:limit]
        return [(self.entries[self._codes[i]], float(scores[i])) for i in top]

    @staticmethod
    def describe_unknown(code: str) -> str:
        system = DTC_SYSTEMS.get(code[:1].upper(), "an unknown system")
        generic = "generic (SAE)" if code[1:2] == "0" else "manufacturer-specific"
        return f"{code} is a {generic} fault code in the {system}. It is not in the local knowledge base yet."

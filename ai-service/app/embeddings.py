"""
Text -> vector. The default HashingEmbedder needs no model download and works offline, which is
enough for a knowledge base of a few hundred entries. Swap in FastEmbed for real semantic search.
"""
import re
import zlib

import numpy as np

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = {
    "the", "a", "an", "and", "or", "of", "to", "is", "in", "on", "for", "with", "be", "can", "it",
    "this", "that", "are", "as", "at", "by", "from", "not", "if", "its", "my", "what", "why", "how",
    "does", "do", "i", "me", "car", "vehicle",
}


class HashingEmbedder:
    def __init__(self, dim: int = 512):
        self.dim = dim

    @staticmethod
    def _tokens(text: str) -> list[str]:
        words = [w for w in _TOKEN.findall(text.lower()) if w not in _STOP]
        tokens = list(words)
        tokens += [f"{a}_{b}" for a, b in zip(words, words[1:])]
        # crude stemming so "overheating" ~ "overheat", "misfires" ~ "misfire"
        tokens += [w[:5] for w in words if len(w) > 5]
        # DTC families: P0301 also matches "p030" (misfire family) and "p03"
        for w in words:
            if re.fullmatch(r"[pbcu][0-9a-f]{4}", w):
                tokens += [w[:4], w[:3]]
        return tokens

    def embed(self, text: str) -> list[float]:
        vec = np.zeros(self.dim, dtype=np.float32)
        for tok in self._tokens(text):
            h = zlib.crc32(tok.encode())
            vec[h % self.dim] += 1.0 if (h >> 31) & 1 else -1.0
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec /= norm
        return vec.tolist()


class FastEmbedEmbedder:
    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5"):
        from fastembed import TextEmbedding  # optional dependency

        self._model = TextEmbedding(model_name)
        self.dim = len(self.embed("probe"))

    def embed(self, text: str) -> list[float]:
        return next(iter(self._model.embed([text]))).tolist()


def make_embedder(kind: str):
    if kind == "fastembed":
        return FastEmbedEmbedder()
    return HashingEmbedder()

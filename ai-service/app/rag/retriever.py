"""
Fine-tuned retriever: a small sentence-embedding model (all-MiniLM-L6-v2, 22M parameters) fine-tuned on
AutoDiag's own passages (training/train_retriever.py), exported to ONNX and quantised to int8 (~23 MB).

Runs with onnxruntime + tokenizers only (no PyTorch), so it fits a 512 MB server. Search is a dot product
over an in-memory NumPy matrix, like the rest of the knowledge base.
"""
import logging
import time
from pathlib import Path

import numpy as np

from .corpus import Doc

log = logging.getLogger(__name__)
MAX_TOKENS = 128


class OnnxEmbedder:
    """Text -> unit-length vector, with the same mean pooling sentence-transformers uses."""

    def __init__(self, model_dir: Path, threads: int = 1):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tok.enable_truncation(MAX_TOKENS)
        self.tok.enable_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model_dir / "model.onnx"), opts, providers=["CPUExecutionProvider"])
        self._inputs = {i.name for i in self.session.get_inputs()}
        self.dim = self.embed_many(["probe"]).shape[1]

    def embed_many(self, texts: list[str], batch: int = 32) -> np.ndarray:
        out = []
        for i in range(0, len(texts), batch):
            enc = self.tok.encode_batch(texts[i:i + batch])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self._inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            hidden = self.session.run(None, feed)[0]                      # (batch, tokens, dim)
            m = mask[..., None].astype(np.float32)
            vec = (hidden * m).sum(1) / np.clip(m.sum(1), 1e-9, None)
            out.append(vec / np.clip(np.linalg.norm(vec, axis=1, keepdims=True), 1e-9, None))
        return np.vstack(out).astype(np.float32)

    def embed(self, text: str) -> list[float]:
        """Same interface as embeddings.HashingEmbedder, so it can index the knowledge base too."""
        return self.embed_many([text])[0].tolist()


class Retriever:
    def __init__(self, docs: list[Doc], embedder: OnnxEmbedder):
        t = time.perf_counter()
        self.docs = docs
        self.embedder = embedder
        self.matrix = embedder.embed_many([d.text for d in docs])
        log.info("RAG index: %d passages in %.1f s", len(docs), time.perf_counter() - t)

    def search(self, query: str, k: int = 3, kinds: set[str] | None = None) -> list[tuple[Doc, float]]:
        if not query.strip():
            return []
        scores = self.matrix @ self.embedder.embed_many([query])[0]
        hits = []
        for i in np.argsort(-scores):
            if kinds is None or self.docs[i].kind in kinds:
                hits.append((self.docs[i], float(scores[i])))
                if len(hits) == k:
                    break
        return hits


def load(model_dir: Path, docs: list[Doc]) -> Retriever | None:
    if not (model_dir / "model.onnx").exists():
        log.info("No fine-tuned retriever in %s; RAG search uses the knowledge-base embedder", model_dir)
        return None
    try:
        return Retriever(docs, OnnxEmbedder(model_dir))
    except Exception as exc:  # a missing optional dependency must not stop the service
        log.warning("Retriever not loaded: %s", exc)
        return None

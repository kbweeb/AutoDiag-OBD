"""Settings read from environment variables (all optional)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

KNOWLEDGE_FILE = Path(os.getenv("AUTODIAG_KNOWLEDGE_FILE", BASE_DIR / "data" / "dtc_knowledge.json"))

# "auto" (default: the fine-tuned ONNX retriever in models/retriever if present, else "hashing"),
# "hashing" (offline, no model) or "fastembed" (needs `pip install fastembed`)
EMBEDDER = os.getenv("AUTODIAG_EMBEDDER", "auto").lower()

# RAG: fine-tuned retriever + answer writer (training/). Missing folders = feature off.
RETRIEVER_DIR = Path(os.getenv("AUTODIAG_RETRIEVER_DIR", BASE_DIR / "models" / "retriever"))
WRITER_DIR = Path(os.getenv("AUTODIAG_WRITER_DIR", BASE_DIR / "models" / "writer"))
WRITER_ENABLED = os.getenv("AUTODIAG_WRITER", "on").lower() not in ("off", "0", "false")
# URL of the separate writer service (app/writer_service.py). Set on Render; empty = run the writer in-process.
WRITER_URL = os.getenv("AUTODIAG_WRITER_URL", "").strip()
WRITER_BUDGET_S = float(os.getenv("AUTODIAG_WRITER_BUDGET_S", "420"))  # per write-up, then give up
ORT_THREADS = int(os.getenv("AUTODIAG_ORT_THREADS", "1"))

TOP_K = int(os.getenv("AUTODIAG_TOP_K", "4"))

# Trained diagnosis model (python -m app.ml.train). Missing file = knowledge base only.
MODEL_FILE = Path(os.getenv("AUTODIAG_MODEL_FILE", BASE_DIR / "models" / "diagnosis_model.joblib"))

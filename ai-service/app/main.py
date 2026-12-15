"""
AutoDiag AI service.
Run:  uvicorn app.main:app --host 0.0.0.0 --port 8000   (from the ai-service folder)
Docs: http://localhost:8000/docs
"""
import logging
import os
from contextlib import asynccontextmanager

# One car per request: a single thread is faster than spinning up a thread pool for each prediction.
os.environ.setdefault("OMP_NUM_THREADS", "1")

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .diagnosis import DiagnosisEngine
from .embeddings import make_embedder
from .knowledge import KnowledgeBase, load_entries
from .ml.catalog import CAUSES
from .ml.predictor import Predictor
from .rag import corpus as rag_corpus, retriever as rag_retriever, writer as rag_writer
from .schemas import DiagnoseRequest, DiagnoseResponse, KnowledgeEntry

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    entries = load_entries(config.KNOWLEDGE_FILE)
    retriever = rag_retriever.load(config.RETRIEVER_DIR, rag_corpus.build(entries)) \
        if config.EMBEDDER in ("auto", "onnx") else None
    # the fine-tuned retriever's embedder also indexes the knowledge base (semantic search, step 3)
    embedder = retriever.embedder if retriever is not None else make_embedder(config.EMBEDDER)
    kb = KnowledgeBase(entries, embedder)
    state["kb"] = kb
    state["embedder"] = "fine-tuned onnx" if retriever is not None else (
        "hashing" if config.EMBEDDER == "auto" else config.EMBEDDER)
    state["retriever"] = retriever
    if not config.WRITER_ENABLED or retriever is None:
        state["writer"] = None
    elif config.WRITER_URL:
        state["writer"] = rag_writer.RemoteWriter(config.WRITER_URL)
    else:
        state["writer"] = rag_writer.load(config.WRITER_DIR, config.WRITER_BUDGET_S, config.ORT_THREADS)
    state["predictor"] = Predictor.load(config.MODEL_FILE)
    state["modelMtime"] = config.MODEL_FILE.stat().st_mtime if config.MODEL_FILE.exists() else 0.0
    state["engine"] = DiagnosisEngine(kb, state["predictor"], retriever, state["writer"])
    yield


def _refresh_model() -> None:
    """Pick up a newly trained model file without restarting (training writes it atomically)."""
    try:
        mtime = config.MODEL_FILE.stat().st_mtime
    except FileNotFoundError:
        return
    if mtime > state.get("modelMtime", 0.0):
        state["modelMtime"] = mtime
        if (p := Predictor.load(config.MODEL_FILE)) is not None:
            state["predictor"] = p
            state["engine"].predictor = p


app = FastAPI(title="AutoDiag AI Service", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
def health():
    kb: KnowledgeBase = state["kb"]
    return {
        "status": "UP",
        "knowledgeEntries": len(kb.entries),
        "vectorStore": "in-memory numpy",
        "embedder": state["embedder"],
        "model": state["predictor"].version if state.get("predictor") else "not trained",
        "ragPassages": len(state["retriever"].docs) if state.get("retriever") else 0,
        "writer": state["writer"].status() if state.get("writer") else "off",
    }


@app.get("/causes")
def causes():
    """Root causes the model can recognise (the choices when recording a confirmed repair)."""
    return [{"id": c.id, "title": c.title, "system": c.system} for c in CAUSES]


@app.get("/model")
def model_info():
    """Version and held-out evaluation results of the trained diagnosis model."""
    p: Predictor | None = state.get("predictor")
    if p is None:
        raise HTTPException(404, "No trained model. Run: python -m app.ml.train (from the ai-service folder)")
    return {"version": p.version, "trainedAt": p.bundle.get("trainedAt"), "classes": p.classes,
            "systems": p.systems, "metrics": p.metrics}


@app.get("/dtc/{code}", response_model=KnowledgeEntry)
def get_dtc(code: str):
    entry = state["kb"].get(code)
    if entry is None:
        raise HTTPException(404, KnowledgeBase.describe_unknown(code.upper()))
    return entry


@app.get("/search")
def search(q: str, limit: int = 5):
    return [{"code": e.code, "title": e.title, "score": round(s, 3)}
            for e, s in state["kb"].search(q, limit=min(limit, 20))]


@app.get("/writeup/{writeup_id}")
def writeup(writeup_id: str):
    """The fine-tuned writer's version of a diagnosis summary: queued, writing, done, rejected or failed."""
    w = state.get("writer")
    job = w.get(writeup_id) if w else None
    if job is None:
        raise HTTPException(404, "Unknown or expired write-up")
    return job


@app.get("/rag/search")
def rag_search(q: str, limit: int = 5):
    """Search the RAG passages with the fine-tuned retriever."""
    r = state.get("retriever")
    if r is None:
        raise HTTPException(404, "No fine-tuned retriever. Run training/train_retriever.py")
    return [{"id": d.id, "kind": d.kind, "title": d.title, "score": round(s, 3)}
            for d, s in r.search(q, k=min(limit, 20))]


@app.post("/diagnose", response_model=DiagnoseResponse)
def diagnose(req: DiagnoseRequest):
    _refresh_model()
    return state["engine"].diagnose(req)

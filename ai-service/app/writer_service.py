"""
The fine-tuned answer writer as its own small service (it needs a 512 MB server to itself on Render's free plan).

Loads only the ONNX writer: no diagnosis models, no knowledge base.
    uvicorn app.writer_service:app --port 8001
The AI service sends it prompts when AUTODIAG_WRITER_URL points here.
"""
import logging
import os

os.environ.setdefault("OMP_NUM_THREADS", "1")

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import config
from .rag import writer as rag_writer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = FastAPI(title="AutoDiag answer writer", version="1.0.0")
queue = rag_writer.load(config.WRITER_DIR, config.WRITER_BUDGET_S, config.ORT_THREADS)


class Job(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{6,32}$")
    prompt: str = Field(max_length=8000)


@app.get("/health")
def health():
    return {"status": "UP", "writer": queue.status() if queue else "no model"}


@app.post("/jobs")
def submit(job: Job):
    if queue is None:
        raise HTTPException(503, "No writer model in models/writer")
    return {"id": queue.submit(job.prompt, job.id)}


@app.get("/jobs/{job_id}")
def get(job_id: str):
    job = queue.get(job_id) if queue else None
    if job is None:
        raise HTTPException(404, "Unknown or expired job")
    return job

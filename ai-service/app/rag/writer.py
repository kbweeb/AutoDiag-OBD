"""
Fine-tuned answer writer: SmolLM2-135M-Instruct fine-tuned on AutoDiag's own findings -> explanation pairs
(training/train_writer.py), exported to ONNX and quantised to int8. Runs with onnxruntime only.

On a small server (Render free: 0.1 CPU) one write-up takes tens of seconds, so it never blocks a diagnosis:
/diagnose answers at once with the rule-based explanation and a writeupId; the writer works through its
queue in a background thread and GET /writeup/{id} returns the result when it is ready.

Grounding check: the write-up is only accepted if every number and fault code in it also appears in the
findings it was given. Otherwise the job reports "rejected" and the rule-based explanation stands.
"""
import json
import logging
import re
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_CODE = re.compile(r"\b[PBCU][0-9A-F]{4}\b")
MAX_JOBS_KEPT = 200
PREFILL_CHUNK = 32
MODEL_PART_GLOB = "model.onnx.part*"  # GitHub's 100 MB file limit: the model is stored in parts


def _model_file(model_dir: Path) -> Path:
    """model.onnx, joined from its parts first if this is a fresh checkout."""
    f = model_dir / "model.onnx"
    parts = sorted(model_dir.glob(MODEL_PART_GLOB))
    if not f.exists() and parts:
        tmp = f.with_suffix(".joining")
        with open(tmp, "wb") as out:
            for p in parts:
                out.write(p.read_bytes())
        tmp.replace(f)
    return f


def grounded(text: str, prompt: str) -> bool:
    if len(text.split()) < 8:
        return False
    nums = set(_NUMBER.findall(prompt))
    codes = set(_CODE.findall(prompt))
    return all(n in nums for n in _NUMBER.findall(text)) and all(c in codes for c in _CODE.findall(text))


class OnnxWriter:
    def __init__(self, model_dir: Path, threads: int = 1):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        cfg = json.loads((model_dir / "config.json").read_text(encoding="utf-8"))
        gen = json.loads((model_dir / "writer.json").read_text(encoding="utf-8"))
        self.tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.eos = set(gen["eos_ids"])
        self.max_prompt = gen.get("max_prompt_tokens", 640)
        heads = cfg["num_attention_heads"]
        self.kv_heads = cfg.get("num_key_value_heads", heads)
        self.head_dim = cfg.get("head_dim") or cfg["hidden_size"] // heads
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        # no memory arena: the arena keeps its high-water mark forever, which a 512 MB server cannot afford
        opts.enable_cpu_mem_arena = False
        opts.enable_mem_pattern = False
        self.session = ort.InferenceSession(str(_model_file(model_dir)), opts, providers=["CPUExecutionProvider"])
        self.inputs = [i.name for i in self.session.get_inputs()]
        self.past_names = [n for n in self.inputs if n.startswith("past_key_values")]
        self.outputs = [o.name for o in self.session.get_outputs()]
        self.version = gen.get("version", "writer")

    def generate(self, prompt: str, max_new_tokens: int = 420, deadline: float | None = None) -> tuple[str, int, bool]:
        """Greedy decoding with a KV cache. Returns (text, tokens, finished before the limits)."""
        ids = self.tok.encode(prompt, add_special_tokens=False).ids[-self.max_prompt:]
        past = {n: np.zeros((1, self.kv_heads, 0, self.head_dim), dtype=np.float32) for n in self.past_names}
        total = 0

        def step(chunk: list[int]) -> np.ndarray:
            nonlocal total
            total += len(chunk)
            feed = {"input_ids": np.array([chunk], dtype=np.int64),
                    "attention_mask": np.ones((1, total), dtype=np.int64)}
            if "position_ids" in self.inputs:
                feed["position_ids"] = np.arange(total - len(chunk), total, dtype=np.int64)[None]
            feed.update(past)
            res = dict(zip(self.outputs, self.session.run(None, feed)))
            for n in self.past_names:
                past[n] = res[n.replace("past_key_values", "present")]
            return res["logits"][0, -1]

        # read the prompt in small chunks: logits for a whole prompt at once are ~100 MB
        for i in range(0, len(ids), PREFILL_CHUNK):
            logits = step(ids[i:i + PREFILL_CHUNK])
        out_ids: list[int] = []
        finished = False
        for _ in range(max_new_tokens):
            nxt = int(np.argmax(logits))
            if nxt in self.eos:
                finished = True
                break
            out_ids.append(nxt)
            if len(out_ids) >= 4 and self.tok.decode(out_ids[-4:]).find("###") >= 0:
                finished = True
                break
            if deadline is not None and time.monotonic() > deadline:
                break
            logits = step([nxt])
        text = self.tok.decode(out_ids).split("###")[0].strip()
        return text, len(out_ids), finished


class WriterQueue:
    """One background worker; results are kept in memory for the dashboard to collect."""

    def __init__(self, model_dir: Path, time_budget_s: float, threads: int = 1):
        self.model_dir = model_dir
        self.budget = time_budget_s
        self.threads = threads
        self.writer: OnnxWriter | None = None
        self.error: str | None = None
        self.jobs: OrderedDict[str, dict] = OrderedDict()
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="writer")
        self.pool.submit(self._load)  # loads while the service starts answering requests

    def _load(self):
        try:
            t = time.perf_counter()
            self.writer = OnnxWriter(self.model_dir, self.threads)
            log.info("Answer writer %s loaded in %.1f s", self.writer.version, time.perf_counter() - t)
        except Exception as exc:
            self.error = str(exc)
            log.warning("Answer writer not loaded: %s", exc)

    def status(self) -> str:
        return "ready" if self.writer else ("failed: " + self.error if self.error else "loading")

    def submit(self, prompt: str, job_id: str | None = None) -> str:
        job_id = job_id or uuid.uuid4().hex[:12]
        with self.lock:
            self.jobs[job_id] = {"id": job_id, "status": "queued", "queuedAt": time.time()}
            while len(self.jobs) > MAX_JOBS_KEPT:
                self.jobs.popitem(last=False)
        self.pool.submit(self._run, job_id, prompt)
        return job_id

    def _run(self, job_id: str, prompt: str):
        job = self.jobs.get(job_id)
        if job is None:
            return
        if self.writer is None:
            job.update(status="failed", reason=self.status())
            return
        job["status"] = "writing"
        t = time.monotonic()
        try:
            text, n, finished = self.writer.generate(prompt, deadline=t + self.budget)
        except Exception as exc:
            log.exception("Writer failed")
            job.update(status="failed", reason=str(exc))
            return
        secs = time.monotonic() - t
        ok = finished and grounded(text, prompt)
        reason = (None if ok else "ran out of time" if not finished
                  else "mentioned a number or code that is not in the findings")
        job.update(status="done" if ok else "rejected", text=text if ok else None, reason=reason,
                   tokens=n, seconds=round(secs, 1), model=self.writer.version)

    def get(self, job_id: str) -> dict | None:
        return self.jobs.get(job_id)


def load(model_dir: Path, time_budget_s: float, threads: int = 1) -> WriterQueue | None:
    if not (model_dir / "model.onnx").exists() and not any(model_dir.glob(MODEL_PART_GLOB)):
        log.info("No fine-tuned writer in %s; explanations come from app/explain.py only", model_dir)
        return None
    return WriterQueue(model_dir, time_budget_s, threads)


class RemoteWriter:
    """Hands prompts to the writer service (app/writer_service.py) running on its own server.

    On Render's free plan the writer needs a 512 MB instance to itself. Submitting never blocks a diagnosis:
    the POST runs in a background thread with a long timeout, because a sleeping free service takes about a
    minute to wake up.
    """

    def __init__(self, base_url: str):
        import httpx

        self.base = base_url.rstrip("/")
        self.http = httpx.Client(timeout=httpx.Timeout(150.0, connect=150.0))
        self.sent: OrderedDict[str, dict] = OrderedDict()
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="writer-post")

    def status(self) -> str:
        return f"remote ({self.base})"

    def submit(self, prompt: str) -> str:
        job_id = uuid.uuid4().hex[:12]
        self.sent[job_id] = {"id": job_id, "status": "queued", "queuedAt": time.time()}
        while len(self.sent) > MAX_JOBS_KEPT:
            self.sent.popitem(last=False)
        self.pool.submit(self._post, job_id, prompt)
        return job_id

    def _post(self, job_id: str, prompt: str):
        try:
            self.http.post(f"{self.base}/jobs", json={"id": job_id, "prompt": prompt}).raise_for_status()
        except Exception as exc:
            log.warning("Writer service unreachable: %s", exc)
            if job_id in self.sent:
                self.sent[job_id].update(status="failed", reason="writer service unreachable")

    def get(self, job_id: str) -> dict | None:
        local = self.sent.get(job_id)
        if local is None:
            return None
        if local["status"] == "failed":
            return local
        try:
            r = self.http.get(f"{self.base}/jobs/{job_id}", timeout=10.0)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        return local  # still being delivered, or the writer is waking up

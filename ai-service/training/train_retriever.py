"""
Fine-tunes the RAG retriever and exports it for the service.

  base model   sentence-transformers/all-MiniLM-L6-v2 (22M parameters, Apache-2.0)
  training     query -> passage pairs from make_data.py, in-batch negatives (MultipleNegativesRankingLoss)
  export       ONNX, int8 dynamic quantisation -> models/retriever/ (model.onnx + tokenizer.json, ~23 MB)

It reports recall@1, recall@3 and MRR on held-out queries for: the old hashing search, the base model,
and the fine-tuned int8 model the service will actually run.

    training\\.venv\\Scripts\\python -m training.train_retriever
"""
import argparse
import json
import shutil
import time
from pathlib import Path

import numpy as np

from app.embeddings import HashingEmbedder
from app.rag.retriever import OnnxEmbedder

WORK = Path(__file__).parent / "work"
OUT = Path(__file__).resolve().parents[1] / "models" / "retriever"
BASE = "sentence-transformers/all-MiniLM-L6-v2"


def load_jsonl(p: Path) -> list[dict]:
    return [json.loads(line) for line in open(p, encoding="utf-8")]


def score(embed_many, docs: list[dict], evals: list[dict]) -> dict:
    ids = [d["id"] for d in docs]
    D = embed_many([d["text"] for d in docs])
    Q = embed_many([e["query"] for e in evals])
    ranks = []
    for q, e in zip(Q, evals):
        order = np.argsort(-(D @ q))
        ranks.append(1 + [ids[i] for i in order].index(e["doc"]))
    ranks = np.array(ranks)
    return {"recall@1": round(float((ranks == 1).mean()), 3), "recall@3": round(float((ranks <= 3).mean()), 3),
            "mrr": round(float((1 / ranks).mean()), 3), "queries": len(evals)}


def st_embed(model):
    return lambda texts: model.encode(texts, batch_size=64, normalize_embeddings=True, convert_to_numpy=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=5e-5)
    args = ap.parse_args()

    from datasets import Dataset
    from sentence_transformers import (SentenceTransformer, SentenceTransformerTrainer,
                                       SentenceTransformerTrainingArguments, losses)
    from sentence_transformers.training_args import BatchSamplers

    docs = json.load(open(WORK / "corpus.json", encoding="utf-8"))
    text = {d["id"]: d["text"] for d in docs}
    train = load_jsonl(WORK / "retriever_train.jsonl")
    evals = load_jsonl(WORK / "retriever_eval.jsonl")

    h = HashingEmbedder()
    results = {"hashing (before)": score(lambda t: np.array([h.embed(x) for x in t], dtype=np.float32), docs, evals)}

    model = SentenceTransformer(BASE, device="cuda")
    results["all-MiniLM-L6-v2 (not fine-tuned)"] = score(st_embed(model), docs, evals)

    ds = Dataset.from_dict({"anchor": [r["query"] for r in train], "positive": [text[r["doc"]] for r in train]})
    targs = SentenceTransformerTrainingArguments(
        output_dir=str(WORK / "retriever_ckpt"), num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch, learning_rate=args.lr, warmup_ratio=0.1, fp16=True,
        batch_sampler=BatchSamplers.NO_DUPLICATES, save_strategy="no", logging_steps=50, report_to="none",
        seed=0)
    t = time.time()
    SentenceTransformerTrainer(model=model, args=targs, train_dataset=ds,
                               loss=losses.MultipleNegativesRankingLoss(model)).train()
    train_s = time.time() - t
    results["fine-tuned (fp32)"] = score(st_embed(model), docs, evals)
    st_dir = WORK / "retriever_st"
    model.save(str(st_dir))

    # ONNX export + int8 quantisation: what the service runs
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from optimum.onnxruntime import ORTModelForFeatureExtraction

    onnx_dir = WORK / "retriever_onnx"
    ORTModelForFeatureExtraction.from_pretrained(str(st_dir), export=True).save_pretrained(str(onnx_dir))
    OUT.mkdir(parents=True, exist_ok=True)
    quantize_dynamic(str(onnx_dir / "model.onnx"), str(OUT / "model.onnx"), weight_type=QuantType.QInt8)
    shutil.copy(st_dir / "tokenizer.json", OUT / "tokenizer.json")

    emb = OnnxEmbedder(OUT)
    results["fine-tuned int8 ONNX (deployed)"] = score(emb.embed_many, docs, evals)
    t = time.perf_counter()
    for e in evals[:100]:
        emb.embed_many([e["query"]])
    ms = (time.perf_counter() - t) * 10

    meta = {"base": BASE, "trainPairs": len(train), "passages": len(docs), "epochs": args.epochs,
            "trainSeconds": round(train_s, 1), "sizeMB": round((OUT / "model.onnx").stat().st_size / 1e6, 1),
            "queryMs1Thread": round(ms, 1), "results": results}
    (OUT / "metrics.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()

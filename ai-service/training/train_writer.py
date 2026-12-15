"""
Fine-tunes the RAG answer writer and exports it for the service.

  base model   HuggingFaceTB/SmolLM2-135M-Instruct (135M parameters, Apache-2.0)
  training     full fine-tune on findings+passages -> explanation (make_data.py); loss on the answer only
  export       ONNX with KV cache, int8 dynamic quantisation -> models/writer/

Evaluation on held-out simulated cars, with the deployed int8 model: how often the answer passes the
grounding check, similarity to the reference explanation, how often it used the retrieved passage,
and speed on one CPU thread.

    training\\.venv\\Scripts\\python -m training.train_writer
"""
import argparse
import difflib
import json
import shutil
import time
from pathlib import Path

import numpy as np

from app.rag.writer import OnnxWriter, grounded

WORK = Path(__file__).parent / "work"
OUT = Path(__file__).resolve().parents[1] / "models" / "writer"
BASE = "HuggingFaceTB/SmolLM2-135M-Instruct"
MAX_LEN = 640


def load_jsonl(p: Path) -> list[dict]:
    return [json.loads(line) for line in open(p, encoding="utf-8")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=float, default=2)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--eval-n", type=int, default=60)
    args = ap.parse_args()

    import torch
    from transformers import (AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments)

    tok = AutoTokenizer.from_pretrained(BASE)
    model = AutoModelForCausalLM.from_pretrained(BASE, torch_dtype=torch.float32).cuda()
    eos = tok.eos_token_id

    def encode(row):
        p = tok(row["prompt"], add_special_tokens=False)["input_ids"]
        t = tok(row["target"], add_special_tokens=False)["input_ids"] + [eos]
        ids = (p + t)[-MAX_LEN:]
        labels = ([-100] * len(p) + t)[-MAX_LEN:]
        return {"input_ids": ids, "labels": labels}

    train = [encode(r) for r in load_jsonl(WORK / "writer_train.jsonl")]
    lens = [len(x["input_ids"]) for x in train]
    print(f"{len(train)} examples, tokens p50 {int(np.median(lens))} max {max(lens)}")

    def collate(batch):
        n = max(len(b["input_ids"]) for b in batch)
        ids = torch.full((len(batch), n), tok.pad_token_id or eos)
        lab = torch.full((len(batch), n), -100)
        att = torch.zeros((len(batch), n), dtype=torch.long)
        for i, b in enumerate(batch):
            k = len(b["input_ids"])
            ids[i, :k] = torch.tensor(b["input_ids"])
            lab[i, :k] = torch.tensor(b["labels"])
            att[i, :k] = 1
        return {"input_ids": ids, "labels": lab, "attention_mask": att}

    targs = TrainingArguments(
        output_dir=str(WORK / "writer_ckpt"), num_train_epochs=args.epochs, per_device_train_batch_size=4,
        gradient_accumulation_steps=4, gradient_checkpointing=True, learning_rate=args.lr, lr_scheduler_type="cosine", warmup_ratio=0.05,
        weight_decay=0.0, bf16=True, logging_steps=25, save_strategy="no", report_to="none", seed=0,
        remove_unused_columns=False, dataloader_num_workers=0)
    t = time.time()
    Trainer(model=model, args=targs, train_dataset=train, data_collator=collate).train()
    train_s = time.time() - t

    hf_dir = WORK / "writer_hf"
    model.save_pretrained(str(hf_dir), safe_serialization=True)
    tok.save_pretrained(str(hf_dir))
    del model
    torch.cuda.empty_cache()

    # ONNX export with KV cache + int8 quantisation
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from optimum.onnxruntime import ORTModelForCausalLM

    onnx_dir = WORK / "writer_onnx"
    ORTModelForCausalLM.from_pretrained(str(hf_dir), export=True, use_cache=True).save_pretrained(str(onnx_dir))
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*"):
        f.unlink()
    quantize_dynamic(str(onnx_dir / "model.onnx"), str(OUT / "model.onnx"), weight_type=QuantType.QInt8,
                     use_external_data_format=False)
    shutil.copy(hf_dir / "tokenizer.json", OUT / "tokenizer.json")
    shutil.copy(hf_dir / "config.json", OUT / "config.json")
    version = "smollm2-135m-autodiag-" + time.strftime("%Y%m%d")
    (OUT / "writer.json").write_text(json.dumps({"eos_ids": [eos], "max_prompt_tokens": 480, "version": version}),
                                     encoding="utf-8")

    # evaluate the deployed model
    w = OnnxWriter(OUT, threads=1)
    rows = load_jsonl(WORK / "writer_eval.jsonl")[: args.eval_n]
    ok = finished = used = 0
    sims, secs, toks, samples = [], [], [], []
    for r in rows:
        t = time.perf_counter()
        text, n, fin = w.generate(r["prompt"], max_new_tokens=240)
        secs.append(time.perf_counter() - t)
        toks.append(n)
        finished += fin
        g = fin and grounded(text, r["prompt"])
        ok += g
        sims.append(difflib.SequenceMatcher(None, text, r["target"]).ratio())
        extra = [s for s in ("This usually comes from", "Common causes of", "Check by hand") if s in r["target"]]
        used += bool(extra) and extra[0] in text
        if len(samples) < 3:
            samples.append({"generated": text, "reference": r["target"], "grounded": g})
    n_rag = sum(any(s in r["target"] for s in ("This usually comes from", "Common causes of", "Check by hand"))
                for r in rows)
    meta = {
        "base": BASE, "version": version, "trainExamples": len(train), "epochs": args.epochs,
        "trainSeconds": round(train_s, 1), "sizeMB": round((OUT / "model.onnx").stat().st_size / 1e6, 1),
        "eval": {"cars": len(rows), "finished": round(finished / len(rows), 3),
                 "passedGroundingCheck": round(ok / len(rows), 3),
                 "similarityToReference": round(float(np.mean(sims)), 3),
                 "usedRetrievedPassage": round(used / max(n_rag, 1), 3)},
        "speed1Thread": {"secondsPerAnswer": round(float(np.mean(secs)), 2),
                         "tokensPerSecond": round(sum(toks) / sum(secs), 1)},
        "samples": samples,
    }
    (OUT / "metrics.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(meta, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

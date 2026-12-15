"""
Builds the fine-tuning data for both RAG models from the project's own simulator and knowledge
(no outside data, no outside AI):

  work/writer_train.jsonl, work/writer_eval.jsonl   prompt (findings + passages) -> explanation
  work/retriever_train.jsonl, work/retriever_eval.jsonl   query -> id of the passage that answers it

Every writer example comes from running the real DiagnosisEngine on a simulated car, so the prompts look
exactly like the ones the live service builds. The target is the grounded explanation from app/explain.py
plus one sentence taken from the most relevant retrieved passage: the writer learns to use the passages.

    cd ai-service
    training\\.venv\\Scripts\\python -m training.make_data --cars 4000
"""
import argparse
import json
import random
from pathlib import Path

import numpy as np

from app import config
from app.diagnosis import DiagnosisEngine
from app.embeddings import HashingEmbedder
from app.explain import VERDICT
from app.knowledge import KnowledgeBase, load_entries
from app.ml import incident_text, simulator
from app.ml.catalog import BY_ID, CAUSE_IDS
from app.ml.incidents import PARTS
from app.ml.predictor import Predictor
from app.rag import corpus, prompt
from app.schemas import DiagnoseRequest
from tests.test_model import to_request

WORK = Path(__file__).parent / "work"


def _lower(s: str) -> str:
    return s[:1].lower() + s[1:] if s and not s[:2].isupper() else s


def rag_sentence(doc: corpus.Doc, kb: KnowledgeBase) -> str | None:
    """The one sentence the writer should add from a passage."""
    if doc.kind == "cause":
        c = BY_ID[doc.id.split(":", 1)[1]]
        if c.contributing:
            items = [_lower(x) for x in c.contributing[:2]]
            return f"This usually comes from {' or '.join(items)}."
    elif doc.kind in ("dtc", "symptom"):
        e = kb.get(doc.id)
        if e and e.causes:
            return f"Common causes of {e.code if doc.kind == 'dtc' else _lower(e.title)}: {'; '.join(_lower(x) for x in e.causes[:2])}."
    elif doc.kind == "part":
        return f"Check by hand: {_lower(PARTS[doc.id.split(':', 1)[1]].inspect)}"
    return None


def insert_before_verdict(summary: str, sentence: str) -> str:
    for v in VERDICT.values():
        if summary.endswith(v):
            return summary[: -len(v)].rstrip() + " " + sentence + " " + v
    return summary + " " + sentence


def symptom_question(rng: random.Random, kb: KnowledgeBase, cause_id: str) -> str | None:
    c = BY_ID[cause_id]
    syms = [s for code in c.related_dtcs if (e := kb.get(code)) for s in e.symptoms]
    if not syms:
        return None
    s = _lower(rng.choice(syms))
    return rng.choice(["My car has {s}", "{s} since last week", "there is {s}, what is wrong?",
                       "I noticed {s}", "{s}", "the car started showing {s}"]).format(s=s)


def writer_examples(n_cars: int, seed: int, kb: KnowledgeBase, docs: list[corpus.Doc], evidence_q: list):
    rng_np = np.random.default_rng(seed)
    rng = random.Random(seed)
    engine = DiagnosisEngine(kb, Predictor.load(config.MODEL_FILE))
    by_id = {d.id: d for d in docs}
    incidents, _ = incident_text.generate(n_per_label=200, seed=seed)
    out = []
    for i in range(n_cars):
        cause = "healthy" if rng.random() < 0.08 else rng.choice(CAUSE_IDS[1:])
        h, _ = simulator.simulate(rng_np, cause)
        req = to_request(h, vehicle_id=f"SIM-{i}")
        r = rng.random()
        if r < 0.35:
            req["question"] = rng.choice(incidents)
        elif r < 0.6:
            req["question"] = symptom_question(rng, kb, cause) if cause != "healthy" else None
        if rng.random() < 0.5:
            req["vehicleDescription"] = rng.choice(["Toyota Corolla 2012", "Honda Civic 2015", "Kia Rio 2018",
                                                    "Hyundai Elantra 2014", "Nissan Almera 2010", "my car"])
        resp, f = engine.run(DiagnoseRequest(**req))

        relevant = []
        if f.analysis is not None and f.analysis.rootCause.id != "healthy":
            relevant.append(by_id[f"cause:{f.analysis.rootCause.id}"])
            evidence_q += [(e, f"cause:{f.analysis.rootCause.id}") for e in f.analysis.rootCause.evidence[:1]
                           if f.analysis.rootCause.id == cause]
        if f.incident is not None:
            relevant += [by_id[f"part:{p.id}"] for p in f.incident.parts if p.status == "likely_damaged"][:1]
        relevant += [by_id[e.code] for e in f.kb_primary if e.code in by_id][:1]
        relevant = relevant[:2]
        distractors = [d for d in rng.sample(docs, 3) if d not in relevant][: 3 - len(relevant)]
        passages = relevant + distractors
        rng.shuffle(passages)

        target = resp.summary
        if relevant and (extra := rag_sentence(relevant[0], kb)):
            target = insert_before_verdict(target, extra)
        p = prompt.build(f.vehicle, f.severity, f.incident, f.analysis, f.kb_primary, f.notes,
                         f.unknown_codes, passages)
        out.append({"prompt": p, "target": target, "cause": cause})
    return out


def retriever_pairs(kb: KnowledgeBase, docs: list[corpus.Doc], rng: random.Random) -> list[tuple[str, str]]:
    pairs = []
    for d in docs:
        if d.kind in ("dtc", "symptom"):
            e = kb.get(d.id)
            pairs += [(e.title, d.id), (e.description.split(". ")[0], d.id)]
            pairs += [(rng.choice(["", "my car has ", "I have ", "why is there "]) + _lower(s), d.id) for s in e.symptoms]
            pairs += [(_lower(c), d.id) for c in e.causes]
            if len(e.symptoms) >= 2:
                a, b = rng.sample(e.symptoms, 2)
                pairs.append((f"{_lower(a)} and {_lower(b)}", d.id))
            if d.kind == "dtc":
                pairs.append((f"what does {e.code} mean", d.id))
        elif d.kind == "cause":
            c = BY_ID[d.id.split(":", 1)[1]]
            pairs += [(c.title, d.id), (c.mechanism.split(". ")[0], d.id)]
            pairs += [(_lower(x), d.id) for x in c.contributing]
            pairs += [(f"how do I fix {_lower(c.title)}", d.id)]
        else:
            p = PARTS[d.id.split(":", 1)[1]]
            pairs += [(p.name, d.id), (f"is my {_lower(p.name)} damaged", d.id), (p.why.split(". ")[0], d.id),
                      (f"how do I check the {_lower(p.name)}", d.id)]
    return pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cars", type=int, default=4000)
    ap.add_argument("--eval-cars", type=int, default=300)
    args = ap.parse_args()
    WORK.mkdir(exist_ok=True)

    kb = KnowledgeBase(load_entries(config.KNOWLEDGE_FILE), HashingEmbedder())
    docs = corpus.build(list(kb.entries.values()))
    rng = random.Random(0)

    evidence_q: list[tuple[str, str]] = []
    train = writer_examples(args.cars, seed=11, kb=kb, docs=docs, evidence_q=evidence_q)
    evals = writer_examples(args.eval_cars, seed=97, kb=kb, docs=docs, evidence_q=[])  # different cars
    for name, rows in (("writer_train", train), ("writer_eval", evals)):
        with open(WORK / f"{name}.jsonl", "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)

    # retriever: hold out 20% of the queries of every passage for evaluation
    pairs = retriever_pairs(kb, docs, rng) + list(dict.fromkeys(evidence_q))[:1500]
    pairs = list(dict.fromkeys(p for p in pairs if p[0].strip()))
    rng.shuffle(pairs)
    by_doc: dict[str, list] = {}
    for q, d in pairs:
        by_doc.setdefault(d, []).append(q)
    tr, ev = [], []
    for d, qs in by_doc.items():
        cut = max(1, len(qs) // 5) if len(qs) >= 3 else 0
        ev += [{"query": q, "doc": d} for q in qs[:cut]]
        tr += [{"query": q, "doc": d} for q in qs[cut:]]
    for name, rows in (("retriever_train", tr), ("retriever_eval", ev)):
        with open(WORK / f"{name}.jsonl", "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    with open(WORK / "corpus.json", "w", encoding="utf-8") as fh:
        json.dump([d.__dict__ for d in docs], fh, ensure_ascii=False)

    print(f"passages {len(docs)} | writer train {len(train)} eval {len(evals)} | "
          f"retriever train {len(tr)} eval {len(ev)}")
    print("example prompt:\n" + train[1]["prompt"] + train[1]["target"])


if __name__ == "__main__":
    main()

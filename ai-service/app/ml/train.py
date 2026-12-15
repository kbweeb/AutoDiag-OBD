"""
Train the diagnosis + prognosis model.

    cd ai-service
    ..\\venv\\Scripts\\python -m app.ml.train                 # one run (~40k simulated cars, a few minutes)
    ..\\venv\\Scripts\\python -m app.ml.train --per-class 400  # quick run
    ..\\venv\\Scripts\\python -m app.ml.overnight --until 07:00  # keep improving until a deadline
    ..\\venv\\Scripts\\python -m app.ml.train --cases http://localhost:8081/api/v1/training/cases

`--cases` adds real, mechanic-confirmed repairs recorded in the dashboard (a backend URL or a saved JSON
file). They are first used to measure the simulator-only model on real cars it has never seen, then
added to the root-cause training set with a higher weight (--real-weight).

Writes models/diagnosis_model.joblib (loaded by the API, swapped in atomically) and models/metrics.json.

Trained heads (HistGradientBoosting, which handles the missing values in short histories natively):
  cause      classifier over catalog.CAUSES
  severity   how developed the fault is now (0-1)
  onset      days since the fault started (log scale)
  ttc        days until it becomes critical (log scale), for faults that can
The 30-day risk of each outcome is computed from these (prognosis.py), not learned.
"""
import argparse
import json
import os
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from joblib import Parallel, delayed
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, top_k_accuracy_score
from threadpoolctl import threadpool_limits

from . import simulator
from .catalog import BY_ID, CAUSE_IDS, SYSTEMS
from .features import FEATURE_NAMES, METRIC_NAMES, extract
from .predictor import Predictor
from .prognosis import risk_30d
from ..schemas import DiagnoseRequest

MODEL_DIR = Path(__file__).resolve().parents[2] / "models"
MODEL_FILE = MODEL_DIR / "diagnosis_model.joblib"
METRICS_FILE = MODEL_DIR / "metrics.json"
MODEL_VERSION = "2.0.0"
HEALTHY = CAUSE_IDS.index("healthy")
AGE_COL = FEATURE_NAMES.index("veh__ageYears")

DEFAULT_CLF = dict(learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=20, l2_regularization=1.0, max_iter=500)
DEFAULT_REG = dict(learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=20, l2_regularization=1.0, max_iter=400)


# ------------------------------------------------------------------ data

def _simulate_chunk(seed: int, jobs: list[str]):
    rng = np.random.default_rng(seed)
    X, rows = [], []
    for cause in jobs:
        h, lab = simulator.simulate(rng, cause)
        X.append(extract(h))
        rows.append(lab)
    return np.stack(X), rows


def build_dataset(per_class: int, healthy: int, seed: int, n_jobs: int = -1):
    jobs = [c for c in CAUSE_IDS for _ in range(healthy if c == "healthy" else per_class)]
    rng = np.random.default_rng(seed)
    rng.shuffle(jobs)
    chunks = [jobs[i:i + 500] for i in range(0, len(jobs), 500)]
    parts = Parallel(n_jobs=n_jobs)(delayed(_simulate_chunk)(seed * 1000 + i, ch) for i, ch in enumerate(chunks))
    X = np.concatenate([p[0] for p in parts]).astype(np.float32)
    labels = [r for p in parts for r in p[1]]
    y = np.array([CAUSE_IDS.index(r["cause"]) for r in labels])
    sev = np.array([r["severity"] for r in labels], dtype=np.float32)
    onset = np.array([r["onset_days"] for r in labels], dtype=np.float32)
    ttc = np.array([r["ttc_days"] for r in labels], dtype=np.float32)
    risks = np.stack([r["risks"] for r in labels]).astype(np.float32)
    return X, y, sev, onset, ttc, risks


def load_real_cases(src: str) -> tuple[np.ndarray, np.ndarray, dict]:
    """Backend export of confirmed repairs (URL or JSON file) -> features, labels, and what was skipped."""
    if src.startswith(("http://", "https://")):
        import httpx
        resp = httpx.get(src, timeout=120)
        resp.raise_for_status()
        cases = resp.json()
    else:
        cases = json.loads(Path(src).read_text(encoding="utf-8"))

    X, y, skipped = [], [], Counter()
    for case in cases:
        cause = case.get("confirmedCause")
        if cause not in CAUSE_IDS:
            skipped["cause not in catalogue"] += 1
            continue
        if not case.get("payload"):
            skipped["no recorded data"] += 1
            continue
        try:
            built = Predictor.build_history(DiagnoseRequest(**case["payload"]))
        except Exception:
            skipped["unreadable data"] += 1
            continue
        if built is None:
            skipped["too little data"] += 1
            continue
        X.append(extract(built[0]))
        y.append(CAUSE_IDS.index(cause))
    X_arr = np.stack(X) if X else np.empty((0, len(FEATURE_NAMES)), dtype=np.float32)
    return X_arr, np.asarray(y, dtype=int), {"received": len(cases), "skipped": dict(skipped)}


# ------------------------------------------------------------------ models

def make_clf(**params):
    return HistGradientBoostingClassifier(early_stopping=True, validation_fraction=0.1, n_iter_no_change=25,
                                          random_state=0, **{**DEFAULT_CLF, **params})


def make_reg(loss="squared_error", **params):
    return HistGradientBoostingRegressor(loss=loss, early_stopping=True, validation_fraction=0.1,
                                         n_iter_no_change=25, random_state=0, **{**DEFAULT_REG, **params})


def fit_regressors(X, y, sev, onset, ttc, reg_params: dict | None = None) -> dict:
    reg_params = reg_params or {}
    faulty = y != HEALTHY
    crit_ok = np.array([BY_ID[CAUSE_IDS[c]].can_become_critical for c in y]) & faulty
    return {
        "severity": make_reg(**reg_params).fit(X[faulty], sev[faulty]),
        "onset": make_reg("absolute_error", **reg_params).fit(X[faulty], np.log1p(onset[faulty])),
        "ttc": make_reg("absolute_error", **reg_params).fit(X[crit_ok], np.log1p(ttc[crit_ok])),
    }


def latency_ms(models: dict, x: np.ndarray, repeats: int = 30) -> float:
    """Single-car prediction time with one thread, as the API runs it."""
    row = x[:1]
    with threadpool_limits(1):
        for m in models.values():  # warm-up
            m.predict(row)
        t = time.perf_counter()
        for _ in range(repeats):
            models["cause"].predict_proba(row)
            for k in ("severity", "onset", "ttc"):
                models[k].predict(row)
    return (time.perf_counter() - t) / repeats * 1000


def predicted_risks(models: dict, X: np.ndarray) -> np.ndarray:
    proba = models["cause"].predict_proba(X)
    sev = np.clip(models["severity"].predict(X), 0, 1)
    ttc = np.expm1(models["ttc"].predict(X))
    classes = [CAUSE_IDS[i] for i in models["cause"].classes_]
    out = np.empty((len(X), len(SYSTEMS)), dtype=np.float32)
    for i in range(len(X)):
        top = classes[int(proba[i].argmax())]
        r = risk_30d(dict(zip(classes, proba[i])), 0.0 if top == "healthy" else float(sev[i]),
                     float(ttc[i]) if BY_ID[top].can_become_critical else None, float(X[i, AGE_COL]))
        out[i] = [r[s] for s in SYSTEMS]
    return out


def evaluate(models: dict, test) -> dict:
    Xt, yt, sevt, onsett, ttct, riskst = test
    proba = models["cause"].predict_proba(Xt)
    pred = models["cause"].classes_[proba.argmax(1)]
    faulty = yt != HEALTHY
    crit_ok = np.array([BY_ID[CAUSE_IDS[c]].can_become_critical for c in yt]) & faulty
    labels_idx = list(range(len(CAUSE_IDS)))
    cm = confusion_matrix(yt, pred, labels=labels_idx)
    confusions = sorted(((int(cm[i, j]), CAUSE_IDS[i], CAUSE_IDS[j]) for i in labels_idx for j in labels_idx
                         if i != j and cm[i, j]), reverse=True)[:10]
    onset_pred = np.expm1(models["onset"].predict(Xt[faulty]))
    onset_err = np.abs(onset_pred - onsett[faulty])
    ttc_pred = np.expm1(models["ttc"].predict(Xt[crit_ok]))
    soon = ttct[crit_ok] <= 60
    risk = predicted_risks(models, Xt)
    return {
        "rootCause": {
            "accuracy": round(float(accuracy_score(yt, pred)), 4),
            "top3Accuracy": round(float(top_k_accuracy_score(yt, proba, k=3, labels=labels_idx)), 4),
            "macroF1": round(float(f1_score(yt, pred, average="macro")), 4),
            "healthyFalseAlarmRate": round(float((pred[~faulty] != HEALTHY).mean()), 4),
            "missedFaultRate": round(float((pred[faulty] == HEALTHY).mean()), 4),
            "recallPerCause": {CAUSE_IDS[i]: round(float(cm[i, i] / max(cm[i].sum(), 1)), 3) for i in labels_idx},
            "topConfusions": [{"count": c, "actual": a, "predicted": p} for c, a, p in confusions],
        },
        "faultSeverityMAE": round(float(np.abs(np.clip(models["severity"].predict(Xt[faulty]), 0, 1) - sevt[faulty]).mean()), 4),
        "onset": {
            "medianAbsErrorDays": round(float(np.median(onset_err)), 2),
            "medianAbsErrorDaysWithinHistory": round(float(np.median(onset_err[onsett[faulty] <= 60])), 2),
            "within30PctOrSevenDays": round(float((onset_err <= np.maximum(7, 0.3 * onsett[faulty])).mean()), 4),
        },
        "timeToCritical": {"medianAbsErrorDaysWhenDueWithin60":
                           round(float(np.median(np.abs(ttc_pred[soon] - ttct[crit_ok][soon]))), 2)},
        "risk30dMAE": {s: round(float(np.abs(risk[:, j] - riskst[:, j]).mean()), 4) for j, s in enumerate(SYSTEMS)},
    }


def healthy_reference(X: np.ndarray, y: np.ndarray) -> dict:
    """Median and robust spread of each metric on healthy cars, used to word the evidence."""
    healthy = X[y == HEALTHY]
    ref = {}
    for m in METRIC_NAMES:
        for stat in ("now", "recent"):
            col = healthy[:, FEATURE_NAMES.index(f"{m}__{stat}")]
            col = col[~np.isnan(col)]
            if col.size == 0:
                continue
            q25, q50, q75, q99 = np.percentile(col, [25, 50, 75, 99])
            ref[f"{m}__{stat}"] = {"median": float(q50), "scale": float(max((q75 - q25) / 1.35, 1e-3)),
                                   "p99": float(q99)}
    return ref


def save(models: dict, reference: dict, metrics: dict, out_dir: Path = MODEL_DIR) -> Path:
    """Write the bundle atomically, so a running API never loads a half-written file."""
    out_dir.mkdir(parents=True, exist_ok=True)
    model_file = out_dir / MODEL_FILE.name
    bundle = {"version": metrics["modelVersion"], "trainedAt": metrics["trainedAt"], "featureNames": FEATURE_NAMES,
              "classes": CAUSE_IDS, "systems": list(SYSTEMS), "models": models, "reference": reference,
              "metrics": metrics}
    tmp = model_file.with_suffix(".tmp")
    joblib.dump(bundle, tmp, compress=3)
    os.replace(tmp, model_file)
    (out_dir / METRICS_FILE.name).write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return model_file


def size_mb(models: dict) -> float:
    import io
    buf = io.BytesIO()
    joblib.dump(models, buf, compress=3)
    return buf.tell() / 1e6


# ------------------------------------------------------------------ one-off run

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-class", type=int, default=1600)
    ap.add_argument("--healthy", type=int, default=None, help="healthy cars (default 3x per-class)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--jobs", type=int, default=-1)
    ap.add_argument("--cases", help="confirmed repairs: backend URL (.../api/v1/training/cases) or JSON file")
    ap.add_argument("--real-weight", type=float, default=20.0,
                    help="how much one real repair counts compared with one simulated car")
    ap.add_argument("--out-dir", help="where to write the model (default: ai-service/models)")
    args = ap.parse_args()
    healthy_n = args.healthy or 3 * args.per_class

    t0 = time.time()
    X, y, sev, onset, ttc, _ = build_dataset(args.per_class, healthy_n, args.seed, args.jobs)
    test = build_dataset(max(150, args.per_class // 5), max(450, healthy_n // 5), args.seed + 101, args.jobs)
    print(f"simulated {len(y)} training + {len(test[1])} test cars in {time.time() - t0:.0f}s")

    t0 = time.time()
    models = {"cause": make_clf().fit(X, y)}
    real_metrics = None
    if args.cases:
        Xr, yr, info = load_real_cases(args.cases)
        real_metrics = {**info, "used": int(len(yr)), "trainingWeight": args.real_weight,
                        "byCause": dict(Counter(CAUSE_IDS[i] for i in yr))}
        print(f"real repairs: {info['received']} received, {len(yr)} usable, skipped {info['skipped']}")
        if len(yr):
            pr = models["cause"].predict_proba(Xr)
            real_metrics["simulatorOnlyAccuracy"] = round(float((pr.argmax(1) == yr).mean()), 4)
            print(f"simulator-only model on real repairs: {real_metrics['simulatorOnlyAccuracy']:.1%}")
            w = np.concatenate([np.ones(len(y)), np.full(len(yr), args.real_weight)])
            models["cause"] = make_clf().fit(np.vstack([X, Xr]), np.concatenate([y, yr]), sample_weight=w)
    models.update(fit_regressors(X, y, sev, onset, ttc))
    print(f"trained in {time.time() - t0:.0f}s")

    metrics = {"modelVersion": MODEL_VERSION, "trainedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "trainingCars": int(len(y)), "testCars": int(len(test[1])), "features": len(FEATURE_NAMES),
               **evaluate(models, test), "realRepairs": real_metrics,
               "efficiency": {"predictMsPerCar": round(latency_ms(models, test[0]), 2),
                              "modelSizeMB": round(size_mb(models), 2)}}
    print(json.dumps({k: metrics[k] for k in ("rootCause", "efficiency")}, indent=1)[:1500])
    path = save(models, healthy_reference(X, y), metrics, Path(args.out_dir) if args.out_dir else MODEL_DIR)
    print(f"saved {path} ({path.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()

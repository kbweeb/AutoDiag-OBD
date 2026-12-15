"""
Long training run: keeps improving the diagnosis model until a deadline, then stops.

    cd ai-service
    ..\\venv\\Scripts\\python -m app.ml.overnight --until 07:00

Each round it
  1. simulates more cars, so the training pool grows (up to --max-per-class cars per fault),
  2. tries a few hyperparameter settings for the root-cause classifier (plus the best so far),
  3. keeps a setting only if it beats the best validation accuracy AND predicts one car within
     --budget-ms on one thread and stays under --max-size-mb (so the model never gets slow or bloated),
  4. when something improved, refits the severity/onset/time-to-critical regressors on the bigger pool,
     scores everything on a separate test set that is never used for choosing, and saves the model.
     The API reloads the file on its next request, so the live service always has the best model so far.

Validation (for choosing) and test (for reporting) cars come from their own simulator seeds. Nothing is
started that would not finish before the deadline. Progress: models/overnight/progress.md and log.jsonl.
"""
import argparse
import itertools
import json
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from .catalog import CAUSE_IDS
from .features import FEATURE_NAMES
from .train import (MODEL_DIR, MODEL_FILE, MODEL_VERSION, build_dataset, evaluate, fit_regressors, healthy_reference,
                    latency_ms, make_clf, save, size_mb)

OUT = MODEL_DIR / "overnight"
GRID = {
    "learning_rate": [0.05, 0.08, 0.12],
    "max_leaf_nodes": [31, 63, 127],
    "min_samples_leaf": [20, 50, 100],
    "l2_regularization": [0.5, 1.0, 3.0],
    "max_features": [0.5, 0.8, 1.0],
}


def _deadline(until: str) -> datetime:
    hh, mm = map(int, until.split(":"))
    now = datetime.now()
    d = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return d if d > now else d + timedelta(days=1)


def _left(deadline: datetime) -> float:
    return (deadline - datetime.now()).total_seconds()


class Log:
    def __init__(self, out: Path):
        out.mkdir(parents=True, exist_ok=True)
        self.jsonl = out / "log.jsonl"
        self.md = out / "progress.md"
        self.rows: list[dict] = []
        if self.jsonl.exists():          # keep earlier runs in the progress table
            for line in self.jsonl.read_text(encoding="utf-8").splitlines():
                try:
                    self.rows.append(json.loads(line))
                except ValueError:
                    pass

    def event(self, **row):
        row = {"time": datetime.now().strftime("%H:%M:%S"), **row}
        self.rows.append(row)
        with self.jsonl.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        print(" | ".join(f"{k}={v}" for k, v in row.items()), flush=True)

    def write_progress(self, deadline, best, pool_cars):
        lines = [f"# Overnight training\n",
                 f"Updated {datetime.now():%H:%M}, stops by {deadline:%H:%M}. Training pool: {pool_cars:,} simulated cars.\n"]
        if best:
            m = best["metrics"]
            lines += [
                "## Current best model (live in the API)\n",
                f"- Root-cause accuracy on held-out test cars: **{m['rootCause']['accuracy']:.2%}** "
                f"(top-3 {m['rootCause']['top3Accuracy']:.2%}, macro-F1 {m['rootCause']['macroF1']:.3f})",
                f"- Healthy cars wrongly flagged: {m['rootCause']['healthyFalseAlarmRate']:.2%}; "
                f"faults missed: {m['rootCause']['missedFaultRate']:.2%}",
                f"- Onset error (median): {m['onset']['medianAbsErrorDays']} days; "
                f"time-to-critical error: {m['timeToCritical']['medianAbsErrorDaysWhenDueWithin60']} days",
                f"- Speed: {m['efficiency']['predictMsPerCar']} ms per car (1 CPU thread); size {m['efficiency']['modelSizeMB']} MB",
                f"- Settings: `{json.dumps(best['params'])}`\n",
            ]
        lines += ["## Candidates tried\n", "| time | pool | settings | val acc | ms/car | MB | fit s | kept |",
                  "|---|---|---|---|---|---|---|---|"]
        for r in self.rows:
            if r.get("event") == "candidate":
                lines.append(f"| {r['time']} | {r['pool']:,} | `{r['params']}` | {r['valAccuracy']:.4f} | "
                             f"{r['msPerCar']} | {r['sizeMB']} | {r['fitSeconds']} | {'yes' if r['kept'] else ''} |")
        self.md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _stay_awake() -> None:
    """Ask Windows not to idle-sleep while this process runs (released automatically when it exits)."""
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    except (AttributeError, OSError):
        pass  # not Windows


def main():
    _stay_awake()
    ap = argparse.ArgumentParser()
    ap.add_argument("--until", default="07:00", help="local time to be finished by (HH:MM)")
    ap.add_argument("--start-per-class", type=int, default=2000)
    ap.add_argument("--max-per-class", type=int, default=12000)
    ap.add_argument("--candidates", type=int, default=3, help="new settings tried per round")
    ap.add_argument("--budget-ms", type=float, default=15.0, help="max root-cause prediction time per car (1 thread)")
    ap.add_argument("--max-size-mb", type=float, default=25.0)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--reserve-min", type=float, default=15.0,
                    help="minutes kept free before the deadline for refitting regressors and saving")
    ap.add_argument("--out-dir", help="where to write the model (default: ai-service/models)")
    ap.add_argument("--fresh", action="store_true",
                    help="ignore the saved overnight model and the settings already tried")
    args = ap.parse_args()
    deadline = _deadline(args.until)
    reserve = args.reserve_min * 60
    model_dir = Path(args.out_dir) if args.out_dir else MODEL_DIR
    log = Log(model_dir / "overnight")
    rnd = random.Random(args.seed)
    log.event(event="start", deadline=deadline.strftime("%Y-%m-%d %H:%M"), budgetMs=args.budget_ms)

    t = time.time()
    fixed = max(30, min(300, args.start_per_class // 4))
    val = build_dataset(fixed, 3 * fixed, args.seed + 1)
    test = build_dataset(fixed, 3 * fixed, args.seed + 2)
    log.event(event="fixed-sets", valCars=len(val[1]), testCars=len(test[1]), seconds=round(time.time() - t))

    pool = None
    per_class = 0
    best = None              # {"params", "valAccuracy", "models", "metrics"}
    tried: set[str] = set()
    sec_per_kcar = None      # observed classifier fit time per 1000 cars, worst case so far
    round_no = 0
    all_combos = [dict(zip(GRID, v)) for v in itertools.product(*GRID.values())]
    if not args.fresh:
        best = _resume(model_dir, val, tried, log)

    while True:
        round_no += 1
        # 1. grow the training pool
        target = min(args.max_per_class, args.start_per_class if per_class == 0 else per_class * 2)
        grew = target > per_class
        if grew:
            add = target - per_class
            est = (add * 25 / 1000) * 1.2          # ~1.2 s per 1000 cars simulated on 8 cores
            if _left(deadline) < est + reserve:
                log.event(event="stop", reason="no time to grow the pool")
                break
            t = time.time()
            new = build_dataset(add, 3 * add, args.seed + 100 + round_no)
            pool = new if pool is None else tuple(np.concatenate([a, b]) for a, b in zip(pool, new))
            per_class = target
            log.event(event="pool", round=round_no, cars=len(pool[1]), seconds=round(time.time() - t))
        X, y, sev, onset, ttc, _ = pool
        n_k = len(y) / 1000

        # 2. candidates: best so far (refit on the bigger pool) + untried settings
        fresh = [c for c in all_combos if json.dumps(c, sort_keys=True) not in tried]
        rnd.shuffle(fresh)
        if not grew and not fresh:
            log.event(event="stop", reason="every setting has been tried on the full pool")
            break
        # refitting the best settings only helps when there is more data than last time
        candidates = ([best["params"]] if best and grew else [] if best else [{}]) + fresh[:args.candidates]
        fitted = 0
        improved = False
        best_key = json.dumps(best["params"], sort_keys=True) if best else None
        for params in candidates:
            key = json.dumps(params, sort_keys=True)
            est = (sec_per_kcar or 4.0) * n_k * (0.08 / params.get("learning_rate", 0.08)) * 1.3
            if _left(deadline) < est + reserve:   # leave room for regressors + saving
                log.event(event="skip", params=key, reason=f"needs ~{est / 60:.0f} min, {_left(deadline) / 60:.0f} min left")
                continue
            t = time.time()
            fitted += 1
            clf = make_clf(**params).fit(X, y)
            fit_s = time.time() - t
            sec_per_kcar = max(sec_per_kcar or 0, fit_s / n_k * (params.get("learning_rate", 0.08) / 0.08))
            acc = float((clf.predict(val[0]) == val[1]).mean())
            ms = clf_latency_ms(clf, val[0])
            mb = size_mb({"cause": clf})
            refit = key == best_key
            kept = (ms <= args.budget_ms and mb <= args.max_size_mb
                    and (best is None or acc > best["valAccuracy"] + (0.0 if refit else 0.0005)))
            tried.add(key)
            log.event(event="candidate", round=round_no, pool=len(y), params=key, valAccuracy=round(acc, 4),
                      msPerCar=round(ms, 1), sizeMB=round(mb, 1), fitSeconds=round(fit_s), iterations=clf.n_iter_,
                      kept=bool(kept))
            if kept:
                best = {"params": params, "valAccuracy": acc, "models": {"cause": clf}}
                improved = True

        if fitted == 0 and not improved:
            log.write_progress(deadline, best, len(y))
            log.event(event="stop", reason="nothing else fits in the time left")
            break

        # 3. regressors on the bigger pool + test-set report + save
        if improved:
            if _left(deadline) < reserve * 0.6:
                log.event(event="stop", reason="no time left to refit the regressors")
                break
            t = time.time()
            best["models"].update(fit_regressors(X, y, sev, onset, ttc))
            metrics = {
                "modelVersion": f"{MODEL_VERSION}-overnight", "trainedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "trainingCars": int(len(y)), "testCars": int(len(test[1])), "features": len(FEATURE_NAMES),
                "selectedOn": f"{len(val[1])} validation cars", "params": best["params"],
                **evaluate(best["models"], test),
                "efficiency": {"predictMsPerCar": round(latency_ms(best["models"], test[0]), 2),
                               "modelSizeMB": round(size_mb(best["models"]), 2)},
            }
            best["metrics"] = metrics
            save(best["models"], healthy_reference(X, y), metrics, model_dir)
            log.event(event="saved", testAccuracy=metrics["rootCause"]["accuracy"],
                      msPerCar=metrics["efficiency"]["predictMsPerCar"], sizeMB=metrics["efficiency"]["modelSizeMB"],
                      seconds=round(time.time() - t))
        log.write_progress(deadline, best, len(y))
        if _left(deadline) < reserve:
            log.event(event="stop", reason="deadline reached")
            break

    log.write_progress(deadline, best, len(pool[1]) if pool else 0)
    log.event(event="done", bestTestAccuracy=best["metrics"]["rootCause"]["accuracy"] if best and "metrics" in best else None)


def _resume(model_dir: Path, val, tried: set[str], log: Log):
    """Carry on from the last overnight run: the saved model is the one to beat, tried settings are skipped."""
    import joblib
    for r in log.rows:
        if r.get("event") == "candidate":
            tried.add(r["params"])
    path = model_dir / MODEL_FILE.name
    if not path.exists():
        return None
    bundle = joblib.load(path)
    if not str(bundle.get("version", "")).endswith("-overnight") or bundle.get("featureNames") != FEATURE_NAMES:
        return None
    clf = bundle["models"]["cause"]
    acc = float((clf.predict(val[0]) == val[1]).mean())
    metrics = bundle["metrics"]
    log.event(event="resume", valAccuracy=round(acc, 4), testAccuracy=metrics["rootCause"]["accuracy"],
              trainingCars=metrics.get("trainingCars"), settingsAlreadyTried=len(tried))
    return {"params": metrics.get("params", {}), "valAccuracy": acc, "models": dict(bundle["models"]),
            "metrics": metrics}


def clf_latency_ms(clf, X, repeats: int = 30) -> float:
    """Root-cause classifier time for one car on one thread (the API's setting)."""
    from threadpoolctl import threadpool_limits
    row = X[:1]
    with threadpool_limits(1):
        clf.predict_proba(row)
        t = time.perf_counter()
        for _ in range(repeats):
            clf.predict_proba(row)
    return (time.perf_counter() - t) / repeats * 1000


if __name__ == "__main__":
    main()

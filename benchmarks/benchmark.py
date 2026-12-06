"""VoxGuard AI benchmark. Usage: python benchmarks/benchmark.py [--http] [--sizes 100 500 1000]
Everything reported is measured on THIS machine, on synthetic data. Nothing is extrapolated."""
import argparse
import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="voxguard_bench_")
os.environ.update(DATABASE_URL=f"sqlite:///{TMP}/bench.db", QUEUE_MODE="sync", LLM_PROVIDER="none", LOG_LEVEL="ERROR")

import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from src.database import Base, SessionLocal, engine  # noqa: E402
from src.schemas import CallIn  # noqa: E402
from src.seed import seed_policies  # noqa: E402
from src.services.audit_service import load_policies, process_with_retry, submit_call  # noqa: E402
from src.services.evaluation_graph import run_evaluation  # noqa: E402
from src.services.ingestion import IngestionError  # noqa: E402

DATASET = json.loads((ROOT / "data" / "evaluation_dataset.json").read_text())["calls"]
VALID = [c for c in DATASET if c["expected_status"] != "REJECTED"]
STATUSES = ["SAFE", "VIOLATION", "REVIEW_REQUIRED", "UNDETERMINED", "REJECTED"]


def reset_db():
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine); seed_policies()


def pct(vals, p):
    s = sorted(vals)
    return round(s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))], 3)


def lat_stats(lat_ms, wall_s, failures):
    return {"n": len(lat_ms), "throughput_calls_per_s": round(len(lat_ms) / wall_s, 2), "p50_ms": pct(lat_ms, 50),
            "p95_ms": pct(lat_ms, 95), "p99_ms": pct(lat_ms, 99), "mean_ms": round(statistics.mean(lat_ms), 3), "failures": failures}


def make(n, prefix):
    return [{"call_id": f"{prefix}-{i}", "agent_id": f"agent-{i % 8}", "transcript": VALID[i % len(VALID)]["transcript"]} for i in range(n)]


def quality():
    reset_db()
    with SessionLocal() as db:
        pols = load_policies(db)
    cm = {e: {p: 0 for p in STATUSES} for e in STATUSES}
    for c in DATASET:
        try:
            pred = run_evaluation(c["transcript"], pols, None)["status"]
        except IngestionError:
            pred = "REJECTED"
        cm[c["expected_status"]][pred] += 1
    tp = cm["VIOLATION"]["VIOLATION"]
    fn = sum(v for k, v in cm["VIOLATION"].items() if k != "VIOLATION")
    fp = sum(cm[e]["VIOLATION"] for e in STATUSES if e != "VIOLATION")
    tn = sum(v for e in STATUSES if e != "VIOLATION" for k, v in cm[e].items() if k != "VIOLATION")
    prec, rec = tp / (tp + fp) if tp + fp else 0, tp / (tp + fn) if tp + fn else 0
    correct = sum(cm[s][s] for s in STATUSES)
    return {"dataset_size": len(DATASET), "positives_expected_VIOLATION": tp + fn,
            "binary_confusion": {"TP": tp, "FP": fp, "TN": tn, "FN": fn},
            "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0,
            "false_positive_rate": round(fp / (fp + tn), 4) if fp + tn else 0, "exact_status_accuracy": round(correct / len(DATASET), 4),
            "status_confusion_matrix(rows=expected, cols=predicted)": cm,
            "caveat": "Dataset was authored together with the rules (not held-out); figures are an in-sample regression measure, not generalisation accuracy. LLM evaluation not used."}


def heldout():
    reset_db()
    with SessionLocal() as db:
        pols = load_policies(db)
    cases = json.loads((ROOT / "data" / "heldout_probe.json").read_text())["cases"]
    tp = fp = fn = tn = 0
    for c in cases:
        pred = run_evaluation([{"speaker": "agent", "text": c["agent_text"]}], pols, None)["status"] == "VIOLATION"
        tp += pred and c["expected_violation"]; fn += (not pred) and c["expected_violation"]
        fp += pred and not c["expected_violation"]; tn += (not pred) and not c["expected_violation"]
    return {"n": len(cases), "TP": tp, "FN": fn, "FP": fp, "TN": tn, "precision": round(tp / (tp + fp), 4) if tp + fp else None,
            "recall": round(tp / (tp + fn), 4) if tp + fn else None,
            "caveat": "Tiny (14 cases) probe of unseen paraphrases, deterministic rules only. Shows rule recall does not generalise; the optional LLM layer is meant to address this and was NOT measured."}


def pipeline_only(n):
    with SessionLocal() as db:
        pols = load_policies(db)
    calls, lat, fail = make(n, "p"), [], 0
    t0 = time.perf_counter()
    for c in calls:
        s = time.perf_counter()
        try: run_evaluation(c["transcript"], pols, None)
        except Exception: fail += 1
        lat.append((time.perf_counter() - s) * 1000)
    return lat_stats(lat, time.perf_counter() - t0, fail)


def one(c):
    s = time.perf_counter()
    try:
        with SessionLocal() as db:
            submit_call(db, CallIn(**c))
        ok = process_with_retry(c["call_id"], None) == "COMPLETED"
    except Exception:
        ok = False
    return (time.perf_counter() - s) * 1000, ok


def end_to_end(n, workers, prefix):
    reset_db()
    calls = make(n, prefix)
    t0 = time.perf_counter()
    if workers == 1:
        res = [one(c) for c in calls]
    else:
        with ThreadPoolExecutor(workers) as ex:
            res = list(ex.map(one, calls))
    wall = time.perf_counter() - t0
    return lat_stats([r[0] for r in res], wall, sum(1 for r in res if not r[1]))


def http_bench(n, workers, port=8765):
    import httpx
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{TMP}/http.db"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "src.main:app", "--port", str(port), "--log-level", "error"], cwd=ROOT, env=env)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                if httpx.get(base + "/health", timeout=1).status_code == 200: break
            except Exception: time.sleep(0.2)
        else:
            return "NOT MEASURED (server did not start)"
        calls = make(n, "h")
        client = httpx.Client(base_url=base, timeout=60, limits=httpx.Limits(max_connections=workers))

        def post(c):
            s = time.perf_counter()
            try: ok = client.post("/api/v1/calls", json=c).status_code in (200, 201)
            except Exception: ok = False
            return (time.perf_counter() - s) * 1000, ok
        t0 = time.perf_counter()
        with ThreadPoolExecutor(workers) as ex:
            res = list(ex.map(post, calls))
        wall = time.perf_counter() - t0
        return {**lat_stats([r[0] for r in res], wall, sum(1 for r in res if not r[1])), "workers": workers,
                "note": "HTTP POST /api/v1/calls, client and server on same machine, synchronous processing, SQLite"}
    finally:
        proc.terminate(); proc.wait(10)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", nargs="+", type=int, default=[100, 500, 1000])
    ap.add_argument("--http", action="store_true", help="also benchmark real HTTP via a local uvicorn subprocess")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    out = {"environment": {"platform": platform.platform(), "python": platform.python_version(), "cpu_count": os.cpu_count(),
                           "database": "SQLite (temp file, WAL)", "llm": "disabled (deterministic evaluation only)",
                           "data": "synthetic transcripts cycled from evaluation_dataset.json with unique call_ids (small, repetitive content)"},
           "design_target": {"daily_calls": 100000, "avg_calls_per_second": round(100000 / 86400, 2),
                             "note": "Average rate only; peak-hour load and real transcript sizes are NOT MEASURED."},
           "detection_quality_in_sample": quality(), "detection_quality_heldout_probe": heldout()}
    out["pipeline_only_sequential"] = {str(n): pipeline_only(n) for n in a.sizes}
    out["end_to_end_sequential"] = {str(n): end_to_end(n, 1, f"s{n}") for n in a.sizes}
    out[f"end_to_end_concurrent_{a.workers}_threads"] = {str(n): end_to_end(n, a.workers, f"c{n}") for n in a.sizes}
    out["http_concurrent"] = http_bench(500, a.workers) if a.http else "NOT MEASURED (run with --http)"
    out["peak_rss_mb_benchmark_process"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    out["production_capacity"] = "NOT MEASURED - local single-machine results only; no multi-node, Postgres or LLM-latency load test was run."
    (ROOT / "benchmarks" / "results.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()

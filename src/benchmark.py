"""Benchmark scorecard: does the pipeline find the planted root causes?

For each random seed we generate a FRESH synthetic dataset (same planted events, different noise),
investigate the three scenarios and score the result against what we planted:
  detected            - triage opened a case for the planted defect type
  root cause found    - the top hypothesis is supported by the planted factor(s)
  red herrings out    - no hypothesis relies on a planted red herring
  fix verified        - verification confirms the logged fix with a significant drop
  CAPA complete       - containment + corrective + preventive actions, all pending human approval
"""
import json
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.data_loader import load_all  # noqa: E402
from src.orchestrator import run_investigation, find_logged_fix, run_verification  # noqa: E402

BENCH_FILE = ROOT / "reports" / "benchmark.json"
START = pd.Timestamp("2026-09-01")

SCENARIOS = [
    {"name": "L2 bridging (stencil + pressure)", "day": 30, "defect": "SOLDER_BRIDGING",
     "expect_any": ["stencil_age_hrs", "squeegee_pressure_kgf"], "red_herrings": ["operator_id == 'O3'", "humidity_pct"]},
    {"name": "Bad capacitor batch B-009", "day": 34, "defect": "MISSING_COMPONENT",
     "expect_any": ["batch_id == 'B-009'"], "red_herrings": ["supplier_id == 'S3'"]},
    {"name": "L3 reflow heater degradation", "day": 44, "defect": "COLD_SOLDER_JOINT",
     "expect_any": ["reflow_zone4_temp_c", "reflow_peak_temp_c"], "red_herrings": ["supplier_id == 'S1'", "batch_id == 'B-011'"]},
]
METRICS = ["detected", "root_cause_found", "red_herrings_rejected", "fix_verified", "capa_complete"]


def _score(df, tables, sc, use_llm):
    as_of = START + pd.Timedelta(days=sc["day"])
    from src.triage import detect_cases
    cases = detect_cases(df, as_of)
    idx = next((i for i, c in enumerate(cases) if c["defect_type"] == sc["defect"]), None)
    row = {"scenario": sc["name"], "detected": idx is not None}
    if idx is None:
        return {**row, **{m: False for m in METRICS[1:]}, "top_confidence": None, "engine": "-"}

    t0 = time.time()
    rep = run_investigation(df, tables, as_of, case_index=idx, use_llm=use_llm, save=False)
    hyps = rep["hypotheses"]["hypotheses"]
    top_factors = hyps[0]["supporting_factors"] if hyps else []
    all_factors = [f for h in hyps for f in h["supporting_factors"]]

    row["root_cause_found"] = any(any(k in f for k in sc["expect_any"]) for f in top_factors)
    row["red_herrings_rejected"] = not any(any(bad in f for bad in sc["red_herrings"]) for f in all_factors)

    fix = find_logged_fix(tables, rep["case"])
    verified = False
    if fix is not None:
        fd = pd.Timestamp(fix["date"])
        verified = run_verification(df, rep["case"], fd, fd + pd.Timedelta(days=7))["verdict"] == "VERIFIED"
    row["fix_verified"] = verified

    types = {a["type"] for a in rep["capa"]["actions"]}
    row["capa_complete"] = (types >= {"containment", "corrective", "preventive"}
                            and all(a["status"] == "PENDING_APPROVAL" for a in rep["capa"]["actions"]))
    row["top_confidence"] = hyps[0]["confidence"] if hyps else None
    row["engine"] = rep["engines"]["hypothesis"]
    row["seconds"] = round(time.time() - t0, 1)
    return row


def run_benchmark(seeds=(42, 1, 2, 3, 4), use_llm=False, progress=None, save=True):
    from generate_defecttrace_data import generate
    trials = []
    for n, seed in enumerate(seeds):
        if progress:
            progress(n / len(seeds), f"Seed {seed}: generating data and investigating...")
        if seed == 42:
            df, tables = load_all()
        else:
            tmp = tempfile.mkdtemp(prefix=f"dt_seed{seed}_")
            generate(tmp, seed=seed)
            df, tables = load_all(tmp)
        for sc in SCENARIOS:
            trials.append({"seed": seed, **_score(df, tables, sc, use_llm)})
    if progress:
        progress(1.0, "Done")

    summary = {m: int(sum(1 for t in trials if t.get(m))) for m in METRICS}
    result = {"seeds": list(seeds), "trials": trials, "n": len(trials), "summary": summary,
              "use_llm": use_llm, "generated": pd.Timestamp.now().isoformat()}
    if save:
        BENCH_FILE.parent.mkdir(exist_ok=True)
        BENCH_FILE.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    return result


def load_saved():
    return json.loads(BENCH_FILE.read_text(encoding="utf-8")) if BENCH_FILE.exists() else None

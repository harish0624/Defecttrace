"""Step 4e: Orchestrator - runs the agents in order and returns ONE report.

    Triage -> Evidence -> Memory -> Hypothesis -> CAPA        (run_investigation)
                                      later:  Verification    (run_verification)

Each step is timed and logged in report["trace"] so the UI can show an
"agent activity" timeline. Reports are saved to reports/ for instant demo replay.
"""
import json
import time
from pathlib import Path

import pandas as pd

from src.triage import detect_cases
from src.evidence import build_evidence_pack
from src.memory_agent import find_similar_cases
from src.hypothesis import generate_hypotheses
from src.capa import plan_capa
from src.verification import verify_fix

REPORT_DIR = Path(__file__).resolve().parent.parent / "reports"


def run_investigation(df, tables, as_of, case_index=0, use_llm=True, on_step=None, save=True):
    trace = []

    def step(agent, fn, summarize):
        t0 = time.time()
        out = fn()
        info = summarize(out)
        trace.append({"agent": agent, "seconds": round(time.time() - t0, 2), "result": info})
        if on_step:
            on_step(agent, info)
        return out

    as_of = pd.Timestamp(as_of)
    cases = step("Triage", lambda: detect_cases(df, as_of),
                 lambda c: f"{len(c)} case(s) opened: " + ", ".join(f"{x['defect_type']}@{'/'.join(x['affected_lines'])}" for x in c))
    if not cases:
        return {"status": "NO_CASES", "as_of": as_of.isoformat(), "trace": trace}
    case = cases[min(case_index, len(cases) - 1)]

    pack = step("Evidence", lambda: build_evidence_pack(df, case),
                lambda p: f"{len(p['suspect_factors'])} suspects ranked; " +
                          f"{sum(f['robustness'] == 'robust' for f in p['suspect_factors'])} robust, " +
                          f"{sum(f['robustness'] == 'likely_confounded' for f in p['suspect_factors'])} confounded")

    similar = step("Memory", lambda: find_similar_cases(tables["past_cases"], case, pack),
                   lambda s: f"{len(s)} similar past case(s): " + ", ".join(c["case_id"] for c in s))

    hyp, hyp_meta = step("Hypothesis", lambda: generate_hypotheses(pack, similar, use_llm),
                         lambda r: (f"{len(r[0]['hypotheses'])} hypothesis(es); top confidence "
                                    f"{r[0]['hypotheses'][0]['confidence'] if r[0]['hypotheses'] else 'n/a'} [{r[1]['engine']}]"))

    capa, capa_meta = step("CAPA", lambda: plan_capa(case, pack, hyp, similar, use_llm),
                           lambda r: f"{len(r[0]['actions'])} action(s) drafted, all pending approval [{r[1]['engine']}]")

    report = {
        "status": "OK",
        "case": case,
        "other_open_cases": [{"case_id": c["case_id"], "defect_type": c["defect_type"], "lines": c["affected_lines"]}
                             for c in cases if c is not case],
        "evidence_pack": pack,
        "similar_past_cases": similar,
        "hypotheses": hyp,
        "capa": capa,
        "engines": {"hypothesis": hyp_meta["engine"], "capa": capa_meta["engine"]},
        "guardrail_issues": hyp_meta["guardrail_issues"] + capa_meta["guardrail_issues"],
        "trace": trace,
    }
    if save:
        REPORT_DIR.mkdir(exist_ok=True)
        (REPORT_DIR / f"{case['case_id']}.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return report


def find_logged_fix(tables, case):
    """Demo helper: the fix the 'engineers' later carried out (from capa_log.csv)."""
    log = tables["capa_log"]
    key = case["scope_line"] or "ALL"
    rows = log[(log["line"] == key) & (log["date"] > pd.Timestamp(case["as_of"]))].sort_values("date")
    return None if rows.empty else rows.iloc[0].to_dict()


def run_verification(df, case, fix_date, as_of, window_days=7, target_rate=None):
    return verify_fix(df, case["defect_type"], case["scope_line"], fix_date, as_of,
                      window_days=window_days, target_rate=target_rate or case["target_rate"])

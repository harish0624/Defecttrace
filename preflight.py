"""One-command health check before the demo:   python preflight.py"""
import importlib
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent
results = []


def check(name, ok, detail="", warn=False):
    results.append(("PASS" if ok else ("WARN" if warn else "FAIL"), name, detail))


# 1) packages
for mod in ("streamlit", "pandas", "numpy", "scipy", "docx", "matplotlib", "dotenv", "google.genai", "altair"):
    try:
        importlib.import_module(mod)
        check(f"package {mod}", True)
    except Exception as e:  # noqa: BLE001
        check(f"package {mod}", False, f"missing: {type(e).__name__}  ->  python -m pip install -r requirements.txt")
check("python version", sys.version_info >= (3, 10), sys.version.split()[0])

# 2) data
try:
    from src.data_loader import load_all
    df, tables = load_all()
    check("data loads", len(df) > 30000, f"{len(df):,} boards, {len(tables['past_cases'])} past cases")
except Exception as e:  # noqa: BLE001
    check("data loads", False, str(e))
    df = tables = None

# 3) pipeline smoke test on the three scenarios (no LLM)
if df is not None:
    from src.orchestrator import run_investigation, find_logged_fix, run_verification
    from src.triage import detect_cases
    from src.report_8d import build_8d_report
    expect = {30: ("SOLDER_BRIDGING", ("stencil_age_hrs", "squeegee_pressure_kgf")),
              34: ("MISSING_COMPONENT", ("batch_id == 'B-009'",)),
              44: ("COLD_SOLDER_JOINT", ("reflow_zone4_temp_c", "reflow_peak_temp_c"))}
    for day, (defect, keys) in expect.items():
        try:
            as_of = pd.Timestamp("2026-09-01") + pd.Timedelta(days=day)
            cases = detect_cases(df, as_of)
            idx = next(i for i, c in enumerate(cases) if c["defect_type"] == defect)
            rep = run_investigation(df, tables, as_of, case_index=idx, use_llm=False, save=False)
            top = rep["hypotheses"]["hypotheses"][0]
            hit = any(any(k in f for k in keys) for f in top["supporting_factors"])
            fix = find_logged_fix(tables, rep["case"])
            fd = pd.Timestamp(fix["date"])
            v = run_verification(df, rep["case"], fd, fd + pd.Timedelta(days=7))
            check(f"scenario day {day} ({defect})", hit and v["verdict"] == "VERIFIED",
                  f"root cause {'found' if hit else 'MISSED'}, confidence {top['confidence']}, fix {v['verdict']}")
            if day == 30:
                size = len(build_8d_report(rep, v, fix, {}, None))
                check("8D report builds", size > 20000, f"{size:,} bytes")
        except Exception as e:  # noqa: BLE001
            check(f"scenario day {day}", False, f"{type(e).__name__}: {e}")

# 4) LLM
from src import llm
has_key = bool(llm._get_key("GEMINI_API_KEY") or llm._get_key("GROQ_API_KEY"))
check("API key found", has_key, "" if has_key else "no key: fine for replay mode, needed to record answers", warn=True)
if has_key:
    try:
        txt = llm.ask("Reply with the single word: ready", use_cache=False)
        check("live LLM call", bool(txt.strip()), f"answered by {llm.last_model_used}")
    except Exception as e:  # noqa: BLE001
        check("live LLM call", False, str(e)[:120], warn=True)

# 5) recorded demo (cache + reports)
n_cache = len(list((ROOT / "cache").glob("*.json"))) if (ROOT / "cache").exists() else 0
check("recorded LLM answers (cache/)", n_cache >= 6, f"{n_cache} answers (need 6: 2 per scenario)", warn=True)
reports = sorted((ROOT / "reports").glob("CASE-*.json")) if (ROOT / "reports").exists() else []
llm_backed = 0
for p in reports:
    try:
        llm_backed += "fallback" not in json.loads(p.read_text(encoding="utf-8"))["engines"]["hypothesis"]
    except Exception:  # noqa: BLE001
        pass
check("saved reports backed by the real LLM", llm_backed >= 3, f"{llm_backed} of {len(reports)} saved reports", warn=True)
check("benchmark results saved", (ROOT / "reports" / "benchmark.json").exists(), "", warn=True)

# 6) safety
gi = (ROOT / ".gitignore").read_text() if (ROOT / ".gitignore").exists() else ""
check(".env is git-ignored", ".env" in gi, "NEVER commit your API key")
check("theme config present", (ROOT / ".streamlit" / "config.toml").exists(), "")

icon = {"PASS": "✅", "WARN": "⚠️ ", "FAIL": "❌"}
print()
for status, name, detail in results:
    print(f"{icon[status]} {name:<40} {detail}")
fails = sum(1 for s, *_ in results if s == "FAIL")
warns = sum(1 for s, *_ in results if s == "WARN")
print(f"\n{len(results) - fails - warns} passed, {warns} warnings, {fails} failed")
sys.exit(1 if fails else 0)

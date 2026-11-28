"""Record the real LLM answers for the three demo scenarios, so the hosted app can REPLAY them.

    python warm_cache.py            # run once with your Gemini key in .env
    python warm_cache.py --clear    # wipe old recordings first (do this if you changed prompts or data)

Afterwards commit the cache/ and reports/ folders to GitHub. The deployed app then shows your real
Gemini answers instantly and never needs the API during the demo.
"""
import argparse
import shutil

import pandas as pd

from src import llm
from src.data_loader import load_all
from src.orchestrator import run_investigation
from src.triage import detect_cases

ap = argparse.ArgumentParser()
ap.add_argument("--clear", action="store_true")
args = ap.parse_args()

if args.clear and llm.CACHE_DIR.exists():
    shutil.rmtree(llm.CACHE_DIR)
    print("old cache removed")

if not (llm._get_key("GEMINI_API_KEY") or llm._get_key("GROQ_API_KEY")):
    raise SystemExit("No API key found. Put GEMINI_API_KEY in .env first.")

df, tables = load_all()
start = pd.Timestamp("2026-09-01")
ok = True
for day, defect in ((30, "SOLDER_BRIDGING"), (34, "MISSING_COMPONENT"), (44, "COLD_SOLDER_JOINT")):
    as_of = start + pd.Timedelta(days=day)
    cases = detect_cases(df, as_of)
    idx = next(i for i, c in enumerate(cases) if c["defect_type"] == defect)
    rep = run_investigation(df, tables, as_of, case_index=idx, use_llm=True, save=True)
    h, c = rep["engines"]["hypothesis"], rep["engines"]["capa"]
    good = "fallback" not in h and "fallback" not in c
    ok &= good
    top = rep["hypotheses"]["hypotheses"][0]
    print(f"{'OK ' if good else 'FAIL'} day {day:>2} {defect:<18} hypothesis: {h:<28} CAPA: {c:<28} confidence {top['confidence']}")
    for issue in rep["guardrail_issues"]:
        print("      note:", issue)

print("\nRecorded answers:", len(list(llm.CACHE_DIR.glob('*.json'))), "| saved reports:", len(list(__import__('pathlib').Path('reports').glob('CASE-*.json'))))
print("All three scenarios used the real LLM." if ok else
      "Some scenarios fell back to rule-based agents (see notes). Check your key / quota and run again.")

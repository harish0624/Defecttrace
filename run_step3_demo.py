"""Run from the project root:  python run_step3_demo.py   (no LLM / API key needed)"""
import json
import sys

import pandas as pd

from src.data_loader import load_all
from src.triage import detect_cases
from src.evidence import build_evidence_pack

df, tables = load_all()
START = pd.Timestamp("2026-09-01")
day = lambda n: START + pd.Timedelta(days=n)

SCENARIOS = {
    "30": "Day 30: chronic L2 bridging",
    "34": "Day 34: bad capacitor batch hits all lines",
    "44": "Day 44: L3 reflow degrading (+ L2 bridging still unfixed)",
    "54": "Day 54: after all fixes (should be quiet)",
}

print("=== TRIAGE ===")
for d, title in SCENARIOS.items():
    cases = detect_cases(df, day(int(d)))
    print(f"\n{title}")
    if not cases:
        print("  no cases opened")
    for c in cases:
        lines = ",".join(c["affected_lines"])
        print(f"  #{c['priority']} {c['case_id']}  {c['defect_type']}  lines={lines}  severity={c['severity']}")

if len(sys.argv) > 1:
    d = int(sys.argv[1])
    cases = detect_cases(df, day(d))
    pack = build_evidence_pack(df, cases[0])
    print(f"\n=== EVIDENCE PACK for top case on day {d} ===")
    print(json.dumps(pack, indent=1)[:6000])
else:
    print("\nTip: python run_step3_demo.py 30   -> prints the full evidence pack for the top case that day")

"""Full investigation from the command line.

    python run_step4_demo.py --day 30            # uses your Gemini key
    python run_step4_demo.py --day 34 --offline  # no LLM, rule-based fallback
    python run_step4_demo.py --day 44 --verify   # also verify the logged fix later

Days: 30 = L2 bridging | 34 = bad capacitor batch | 44 = L3 reflow heater
"""
import argparse

import pandas as pd

from src.data_loader import load_all
from src.orchestrator import run_investigation, find_logged_fix, run_verification

ap = argparse.ArgumentParser()
ap.add_argument("--day", type=int, default=30)
ap.add_argument("--case", type=int, default=0, help="0 = highest-priority case")
ap.add_argument("--offline", action="store_true", help="skip the LLM, use rule-based agents")
ap.add_argument("--verify", action="store_true", help="after the investigation, verify the logged fix")
args = ap.parse_args()

df, tables = load_all()
as_of = pd.Timestamp("2026-09-01") + pd.Timedelta(days=args.day)

print(f"\n>>> Investigating as of {as_of.date()} (day {args.day})\n")
report = run_investigation(df, tables, as_of, case_index=args.case, use_llm=not args.offline,
                           on_step=lambda a, msg: print(f"  [{a}] {msg}"))
if report["status"] != "OK":
    raise SystemExit("No cases open at this date.")

case, hyp, capa = report["case"], report["hypotheses"], report["capa"]
print(f"\n=== {case['case_id']}  {case['defect_type']}  lines={','.join(case['affected_lines'])} ===")
print("Summary:", hyp["summary"])
for h in hyp["hypotheses"]:
    print(f"\n  #{h['rank']} {h['title']}   confidence {h['confidence']}%")
    print("     cause:", h["root_cause"])
    for e in h["evidence_table"]:
        print(f"     - {e['condition']}: {e['rate_in_group']:.1%} vs {e['rate_elsewhere']:.1%} (RR {e['relative_risk']}, {e['robustness']})")
    print("     validate:", h["validation_step"])
    if h["similar_past_case"]:
        print("     similar past case:", h["similar_past_case"])
for r in hyp["ruled_out"]:
    print(f"  ruled out: {r['factor']} -> {r['reason']}")
print("  needs human review:", hyp["needs_human_review"])

print("\n--- CAPA plan (all PENDING_APPROVAL) ---")
for a in capa["actions"]:
    print(f"  {a['ticket_id']} [{a['priority']}] {a['type']:<11} -> {a['owner_team']} ({a['system']})")
    print(f"      {a['description']}")
if report["guardrail_issues"]:
    print("\nGuardrail notes:", *report["guardrail_issues"], sep="\n  - ")
print("\nEngines:", report["engines"])

if args.verify:
    fix = find_logged_fix(tables, case)
    if fix is None:
        print("\nNo logged fix for this case.")
    else:
        v = run_verification(df, case, fix["date"], fix["date"] + pd.Timedelta(days=10))
        print(f"\n=== VERIFICATION of {fix['capa_id']} ({fix['action']}) ===")
        print(f"Verdict: {v['verdict']} - {v['detail']}")
        if "before" in v:
            print(f"Rate before {v['before']['rate']:.2%} -> after {v['after']['rate']:.2%} "
                  f"(reduction {v['reduction']:.0%}, p={v['p_value']}, target met: {v['target_met']})")
            if v["control"]:
                print(f"Control lines {v['control']['lines']}: {v['control']['rate_before']:.2%} -> {v['control']['rate_after']:.2%}")

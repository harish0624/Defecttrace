
import json

from src.db import load_analysis_data
from src.orchestrator import run_investigation

df, tables = load_analysis_data()

print("Starting DefectTrace AI investigation...")

report = run_investigation(
    df=df,
    tables=tables,
    as_of="2026-10-12",
    case_index=0,
    use_llm=False,
    save=False
)

print("\nINVESTIGATION STATUS")
print(report.get("status"))

print("\nSELECTED CASE")
print(json.dumps(report.get("case"), indent=2, default=str))

print("\nAGENT EXECUTION TRACE")
for item in report.get("trace", []):
    print(
        item.get("agent"),
        "| Time:", item.get("seconds"), "seconds",
        "| Result:", item.get("result")
    )

print("\nEVIDENCE PACK")
print(json.dumps(
    report.get("evidence_pack"),
    indent=2,
    default=str
))

print("\nSIMILAR HISTORICAL CASES")
print(json.dumps(
    report.get("similar_past_cases"),
    indent=2,
    default=str
))

print("\nHYPOTHESES")
print(json.dumps(
    report.get("hypotheses"),
    indent=2,
    default=str
))

print("\nCAPA PLAN")
print(json.dumps(
    report.get("capa"),
    indent=2,
    default=str
))

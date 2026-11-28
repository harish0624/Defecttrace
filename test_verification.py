
from src.db import load_analysis_data
from src.orchestrator import run_verification

df, tables = load_analysis_data()

print("Available CAPA records:")
print(tables["capa_log"].to_string(index=False))

# Diagnostic only: this date is NOT an asserted intervention.
# We will replace it with the actual corrective-action date.
result = run_verification(
    df=df,
    case={
        "defect_type": "MISSING_COMPONENT",
        "scope_line": None,
        "target_rate": 0.01
    },
    fix_date="2026-10-11",
    as_of="2026-10-30",
    window_days=7
)

print("\nVERIFICATION RESULT")
print(result)

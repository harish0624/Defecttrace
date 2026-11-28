from src.db import load_analysis_data
from src.triage import detect_cases

df, tables = load_analysis_data()

capa_dates = [
    "2026-10-11",
    "2026-10-16",
    "2026-10-21"
]

for date in capa_dates:
    print(f"\n{'=' * 55}")
    print(f"CAPA DATE: {date}")
    print("=" * 55)

    cases = detect_cases(df, as_of=date, window_days=3)

    if not cases:
        print("No matching triage cases found.")

    for case in cases:
        print(
            f"Defect: {case['defect_type']} | "
            f"Lines: {case['affected_lines']} | "
            f"Severity: {case['severity']}"
        )
import pandas as pd

from src.db import load_analysis_data
from src.triage import detect_cases

df, tables = load_analysis_data()

df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
df = df.dropna(subset=["timestamp"])

dates = sorted(df["timestamp"].dt.normalize().unique())

all_cases = []

for day in dates:
    as_of = pd.Timestamp(day) + pd.Timedelta(days=1)

    cases = detect_cases(
        df,
        as_of,
        window_days=3
    )

    for case in cases:
        all_cases.append(case)

all_cases.sort(
    key=lambda x: x["severity"],
    reverse=True
)

print("\nHISTORICAL TRIAGE RESULTS")
print("=" * 60)

for case in all_cases[:15]:
    print("\nCase ID:", case["case_id"])
    print("Defect:", case["defect_type"])
    print("Affected lines:", case["affected_lines"])
    print("Severity:", case["severity"])

    for line in case["per_line"]:
        print(
            line["line"],
            "| Defects:", line["defects"],
            "| Boards:", line["boards"],
            "| Rate:", line["rate"]
        )

print("\nTotal historical cases detected:", len(all_cases))
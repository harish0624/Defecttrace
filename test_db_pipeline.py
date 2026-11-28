
import pandas as pd

from src.db import load_analysis_data
from src.triage import detect_cases


df, tables = load_analysis_data()

print("\nDATABASE CONNECTION SUCCESSFUL")

print("\nInspection records:", len(df))

print("\nAvailable production lines:")
print(df["line"].value_counts())

print("\nDefect distribution:")
print(df["defect_type"].value_counts())

print("\nTimestamp range:")
print(df["timestamp"].min(), "to", df["timestamp"].max())

print("\nHistorical cases:", len(tables["past_cases"]))

as_of = df["timestamp"].max() + pd.Timedelta(seconds=1)

cases = detect_cases(df, as_of)

print("\nTRIAGE RESULTS")

for case in cases:
    print(
        case["case_id"],
        case["defect_type"],
        case["affected_lines"],
        case["severity"]
    )

print("\nTotal cases detected:", len(cases))

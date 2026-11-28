
from src.db import load_analysis_data

df, _ = load_analysis_data()

component_data = df[
    df["batch_id"].notna()
].copy()

s3 = component_data[
    component_data["supplier_id"] == "S3"
]

s3_without_b009 = s3[
    s3["batch_id"] != "B-009"
]

for label, data in [
    ("S3 including B-009", s3),
    ("S3 excluding B-009", s3_without_b009),
    ("B-009 only", s3[s3["batch_id"] == "B-009"])
]:
    defects = (
        data["defect_type"] == "MISSING_COMPONENT"
    ).sum()

    total = len(data)
    rate = defects / total if total else 0

    print(f"\n{label}")
    print("Boards:", total)
    print("Defects:", defects)
    print("Defect rate:", round(rate * 100, 4), "%")

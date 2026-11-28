
from src.db import load_analysis_data

df, tables = load_analysis_data()

batch_id = "B-009"

print("\nBATCH DETAILS")
print(
    tables["batches"][
        tables["batches"]["batch_id"] == batch_id
    ].to_string(index=False)
)

batch_records = df[df["batch_id"] == batch_id].copy()

print("\nBATCH PRODUCTION SUMMARY")
print("Total boards:", len(batch_records))
print("Date range:")
print(
    batch_records["timestamp"].min(),
    "to",
    batch_records["timestamp"].max()
)

print("\nDEFECT DISTRIBUTION")
print(
    batch_records["defect_type"].value_counts().to_string()
)

print("\nLINE-WISE DEFECT DISTRIBUTION")
print(
    batch_records.groupby(
        ["line", "defect_type"]
    ).size().to_string()
)

print("\nSUPPLIER DETAILS")

supplier_ids = batch_records["supplier_id"].dropna().unique()

for supplier_id in supplier_ids:
    print(
        tables["suppliers"][
            tables["suppliers"]["supplier_id"] == supplier_id
        ].to_string(index=False)
    )

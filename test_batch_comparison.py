
from src.db import load_analysis_data

df, tables = load_analysis_data()

component = "CAP-0402-100nF"

batch_info = tables["batches"]
component_batches = batch_info[
    batch_info["component"] == component
]

records = df[
    df["batch_id"].isin(component_batches["batch_id"])
].copy()

print("\nBATCH COMPARISON")
print("=" * 65)

summary = records.groupby("batch_id").agg(
    total_boards=("board_id", "count"),
    missing_component_defects=(
        "defect_type",
        lambda x: (x == "MISSING_COMPONENT").sum()
    ),
    supplier_id=("supplier_id", "first")
)

summary["defect_rate"] = (
    summary["missing_component_defects"]
    / summary["total_boards"]
)

summary = summary.merge(
    component_batches[["batch_id", "received_date", "qty"]],
    on="batch_id",
    how="left"
)

print(
    summary.sort_values(
        "defect_rate",
        ascending=False
    ).to_string(index=False)
)

print("\nSUPPLIER-WISE COMPARISON")
print("=" * 65)

supplier_summary = records.groupby("supplier_id").agg(
    total_boards=("board_id", "count"),
    missing_component_defects=(
        "defect_type",
        lambda x: (x == "MISSING_COMPONENT").sum()
    )
)

supplier_summary["defect_rate"] = (
    supplier_summary["missing_component_defects"]
    / supplier_summary["total_boards"]
)

print(supplier_summary.to_string())

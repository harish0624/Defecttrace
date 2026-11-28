"""Step 1: load the CSVs and join them into one wide table the agents can query."""
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_all(data_dir=None):
    """Returns (df, tables).

    df     -> one row per board with process params, batch and supplier attached
    tables -> the raw small tables (suppliers, past_cases, capa_log, ...)
    """
    DATA = Path(data_dir) if data_dir else DATA_DIR
    insp = pd.read_csv(DATA / "inspections.csv", parse_dates=["timestamp"])
    params = pd.read_csv(DATA / "machine_params.csv", parse_dates=["timestamp"])
    batches = pd.read_csv(DATA / "component_batches.csv")
    suppliers = pd.read_csv(DATA / "suppliers.csv")
    operators = pd.read_csv(DATA / "operators_shifts.csv")
    past_cases = pd.read_csv(DATA / "past_cases.csv", parse_dates=["date"])
    capa_log = pd.read_csv(DATA / "capa_log.csv", parse_dates=["date"])

    # inspections already carries line/shift/operator, so drop the duplicates from params
    params_small = params.drop(columns=["timestamp", "line", "shift", "operator_id"])

    df = (
        insp.merge(params_small, on="param_id", how="left")
        .merge(batches[["batch_id", "supplier_id"]], on="batch_id", how="left")
    )
    df["is_defect"] = df["aoi_result"].eq("FAIL")

    tables = {
        "suppliers": suppliers,
        "operators": operators,
        "batches": batches,
        "past_cases": past_cases,
        "capa_log": capa_log,
    }
    return df, tables


if __name__ == "__main__":
    df, tables = load_all()
    print(df.shape)
    print(df.head(3).T)

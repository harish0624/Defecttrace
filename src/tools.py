"""Step 2: the evidence engine.

Pure pandas/scipy, NO LLM in here. The agents (Step 3) call these functions
and reason over the numbers they return. Keeping the maths deterministic is
what makes every root-cause claim traceable to evidence.
"""
import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency

CATEGORICAL = ["line", "shift", "operator_id", "batch_id", "supplier_id"]
NUMERIC = [
    "stencil_age_hrs",
    "squeegee_pressure_kgf",
    "reflow_peak_temp_c",
    "reflow_zone4_temp_c",
    "placement_offset_um",
    "humidity_pct",
    "belt_speed_cm_min",
]

MIN_N = 200          # minimum boards in a group before we trust its rate
EPS = 1e-4           # smoothing so a zero baseline doesn't give infinite risk
P_THRESHOLD = 0.001  # strict, because we test many candidate factors
MIN_REL_RISK = 1.5


# ---------------------------------------------------------------- helpers
def _prepare(df, defect_type, line=None, start=None, end=None):
    """Filter to a line / time window and add a boolean 'hit' column for the target defect."""
    sub = df
    if line:
        sub = sub[sub["line"] == line]
    if start is not None:
        sub = sub[sub["timestamp"] >= pd.Timestamp(start)]
    if end is not None:
        sub = sub[sub["timestamp"] < pd.Timestamp(end)]
    sub = sub.copy()
    sub["hit"] = sub["defect_type"] == defect_type
    return sub


def _compare(sub, mask, min_n=MIN_N):
    """Defect rate inside the group (mask) vs outside it, with relative risk and chi-square p-value."""
    inside, outside = sub[mask], sub[~mask]
    if len(inside) < min_n or len(outside) < min_n:
        return None
    a, b = int(inside["hit"].sum()), int(outside["hit"].sum())
    if a + b == 0:
        return None
    p = chi2_contingency([[a, len(inside) - a], [b, len(outside) - b]])[1]
    r_in, r_out = a / len(inside), b / len(outside)
    return {
        "n_boards": len(inside),
        "defects": a,
        "rate_in": round(r_in, 4),
        "rate_out": round(r_out, 4),
        "rel_risk": round((r_in + EPS) / (r_out + EPS), 2),
        "p_value": p,
    }


# ---------------------------------------------------------------- tool 1
def rank_factors(df, defect_type, line=None, start=None, end=None, top_k=8):
    """Scan every candidate factor and rank by how much it raises the defect rate.

    Categorical factors: each value (e.g. operator_id == 'O3') vs everyone else.
    Numeric factors: the best "high tail" or "low tail" cut (top/bottom 10/25/50%).
    Returns a DataFrame; `condition` is a pandas query string you can reuse in stratified_check.
    """
    sub = _prepare(df, defect_type, line, start, end)
    findings = []

    for col in CATEGORICAL:
        if (col == "line" and line) or sub[col].nunique() < 2:
            continue
        for val in sub[col].dropna().unique():
            r = _compare(sub, sub[col] == val)
            if r:
                findings.append({"factor": col, "condition": f"{col} == '{val}'", **r})

    for col in NUMERIC:
        best = None
        for q in (0.10, 0.25, 0.50):
            hi, lo = sub[col].quantile(1 - q), sub[col].quantile(q)
            for cond, mask in (
                (f"{col} >= {hi:.3f}", sub[col] >= hi),
                (f"{col} <= {lo:.3f}", sub[col] <= lo),
            ):
                r = _compare(sub, mask)
                if r and (best is None or r["rel_risk"] > best["rel_risk"]):
                    best = {"factor": col, "condition": cond, **r}
        if best:
            findings.append(best)

    if not findings:
        return pd.DataFrame()
    res = pd.DataFrame(findings)
    res = res[(res["p_value"] < P_THRESHOLD) & (res["rel_risk"] >= MIN_REL_RISK)]
    return res.sort_values("rel_risk", ascending=False).head(top_k).reset_index(drop=True)


# ---------------------------------------------------------------- tool 2
def stratified_check(df, defect_type, condition, by, line=None, start=None, end=None, min_n=100):
    """Confounder test: does the factor still raise defects INSIDE each stratum of another variable?

    Example: is operator O3 risky even when we only look at night shift?
        stratified_check(df, "SOLDER_BRIDGING", "operator_id == 'O3'", by="shift", line="L2")
    If the effect survives within each stratum -> likely a real driver.
    If it vanishes -> the factor was just riding along with `by` (confounded).
    """
    sub = _prepare(df, defect_type, line, start, end)
    mask_all = sub.eval(condition)
    rows = []
    for val, grp in sub.groupby(by):
        r = _compare(grp, mask_all.loc[grp.index], min_n=min_n)
        if r:
            rows.append({by: val, **r})
    strata = pd.DataFrame(rows)
    if strata.empty:
        return {"verdict": "INSUFFICIENT DATA", "survives": None, "median_rr": None, "strata": strata}

    median_rr = float(strata["rel_risk"].median())
    # a stratum "supports" the factor only if the effect is both big AND statistically significant
    supports = (strata["rel_risk"] >= MIN_REL_RISK) & (strata["p_value"] < 0.05)
    share = float(supports.mean())
    survives = share >= 0.5
    if survives:
        verdict = (f"SURVIVES controlling for {by}: effect significant in {int(supports.sum())}/{len(strata)} strata "
                   f"(median rel. risk {median_rr:.1f}) -> likely a real driver")
    else:
        verdict = (f"DISAPPEARS controlling for {by}: effect significant in only {int(supports.sum())}/{len(strata)} strata "
                   f"(median rel. risk {median_rr:.1f}) -> likely confounded")
    return {"verdict": verdict, "survives": survives, "median_rr": round(median_rr, 2), "strata": strata}


# ---------------------------------------------------------------- tool 3
def daily_rate(df, defect_type, line=None):
    """Daily defect rate (defects per board) for charts and before/after verification."""
    sub = _prepare(df, defect_type, line)
    out = sub.groupby(sub["timestamp"].dt.date)["hit"].agg(["sum", "count"])
    out["rate"] = (out["sum"] / out["count"]).round(4)
    return out.rename(columns={"sum": "defects", "count": "boards"})

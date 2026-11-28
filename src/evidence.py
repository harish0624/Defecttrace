"""Step 3c: Evidence agent.

Takes a case from Triage and builds an EVIDENCE PACK: ranked suspect factors,
each stress-tested against confounders, plus the defect trend. The pack is small
and fully numeric, so the LLM (Step 4) reasons over facts instead of raw rows.
"""
import pandas as pd

from src.tools import rank_factors, stratified_check, daily_rate, CATEGORICAL, NUMERIC

BASE_CONTROLS = ["shift", "line", "supplier_id"]
# Variables that measure the SAME physical thing. They will always "explain away" each other,
# so we report them as collinear proxies instead of calling the cause confounded.
FAMILY = {"reflow_peak_temp_c": "reflow_thermal", "reflow_zone4_temp_c": "reflow_thermal"}


def _check_summary(res, label):
    strata = res["strata"]
    return {
        "controlled_for": label,
        "verdict": "survives" if res["survives"] else ("disappears" if res["survives"] is False else "insufficient_data"),
        "median_rel_risk": res["median_rr"],
        "strata_used": 0 if strata is None or strata.empty else int(len(strata)),
    }


def _robustness(checks):
    tested = [c for c in checks if c["verdict"] not in ("insufficient_data", "collinear_proxy")]
    if not tested:
        return "untested"
    if all(c["verdict"] == "survives" for c in tested):
        return "robust"
    return "likely_confounded" if any(c["verdict"] == "disappears" for c in tested) else "untested"


def build_evidence_pack(df, case, lookback_days=14, top_k=5):
    end = pd.Timestamp(case["as_of"])
    start = end - pd.Timedelta(days=lookback_days)
    dtype, line = case["defect_type"], case["scope_line"]

    ranked = rank_factors(df, dtype, line=line, start=start, end=end, top_k=top_k)
    data = df.copy()
    scope = df[(df["timestamp"] >= start) & (df["timestamp"] < end)]
    if line:
        scope = scope[scope["line"] == line]
    factors = []

    for i, row in ranked.iterrows():
        checks = []
        # 1) control for the standard categorical variables
        for ctrl in BASE_CONTROLS:
            if ctrl == row["factor"] or (ctrl == "line" and line):
                continue
            res = stratified_check(data, dtype, row["condition"], by=ctrl, line=line, start=start, end=end)
            checks.append(_check_summary(res, ctrl))
        # 2) control for each of the OTHER top suspects (are they just proxies for each other?)
        for j, other in ranked.iterrows():
            if j == i or other["factor"] == row["factor"]:
                continue
            if FAMILY.get(row["factor"]) and FAMILY.get(row["factor"]) == FAMILY.get(other["factor"]):
                checks.append({"controlled_for": other["condition"], "verdict": "collinear_proxy",
                               "median_rel_risk": None, "strata_used": 0})
                continue
            if row["factor"] in CATEGORICAL and other["factor"] in NUMERIC:
                # Hold a continuous variable constant with fine bands, not one cut-off: a single
                # cut leaves residual confounding (e.g. a batch that only exists late in a degradation).
                bands = pd.qcut(scope[other["factor"]], 5, duplicates="drop")
                data["_ctrl"] = None
                data.loc[scope.index, "_ctrl"] = bands.astype(str)
                label = f"{other['factor']} (5 bands)"
            else:
                data["_ctrl"] = data.eval(other["condition"])
                label = other["condition"]
            res = stratified_check(data, dtype, row["condition"], by="_ctrl", line=line, start=start, end=end)
            checks.append(_check_summary(res, label))

        factors.append({
            "rank": len(factors) + 1,
            "factor": row["factor"],
            "condition": row["condition"],
            "boards_in_group": int(row["n_boards"]),
            "defects_in_group": int(row["defects"]),
            "defect_rate_in_group": float(row["rate_in"]),
            "defect_rate_elsewhere": float(row["rate_out"]),
            "relative_risk": float(row["rel_risk"]),
            "p_value": float(f"{row['p_value']:.2e}"),
            "robustness": _robustness(checks),
            "confounder_checks": checks,
        })

    window_all = scope  # boards in the analysis window and scope
    defects_of_type = int((window_all["defect_type"] == dtype).sum())

    trend = daily_rate(df, dtype, line=line)
    trend = trend[(trend.index >= start.date()) & (trend.index < end.date())]

    return {
        "case_id": case["case_id"],
        "defect_type": dtype,
        "scope": line or "all lines (plant-wide)",
        "affected_lines": case["affected_lines"],
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "boards_in_window": int(len(df[(df["timestamp"] >= start) & (df["timestamp"] < end)
                                       & ((df["line"] == line) if line else True)])),
        "target_rate": case["target_rate"],
        "defects_of_type_in_window": defects_of_type,
        "recent_rate_by_line": {p["line"]: p["rate"] for p in case["per_line"]},
        "daily_rate_trend": [[str(d), float(r)] for d, r in trend["rate"].items()],
        "suspect_factors": factors,
    }

"""Business impact estimate for one case.

Every figure is computed from the inspection data PLUS clearly labelled assumptions
(cost per defect, manual investigation time). The assumptions are editable in the UI
and are printed next to every result, because the cost inputs are not real plant data.
"""
import pandas as pd

DEFAULTS = {
    "currency": "₹",
    "rework_cost": 600.0,       # rework labour + materials per defective board
    "scrap_fraction": 0.10,     # share of defective boards that cannot be reworked
    "board_cost": 2500.0,       # cost of a scrapped board
    "manual_hours": 8.0,        # typical engineer time to investigate one recurring defect manually
    "engineer_rate": 500.0,     # cost per engineer hour
}


def cost_per_defect(a):
    return a["rework_cost"] + a["scrap_fraction"] * a["board_cost"]


def _scope_lines(case):
    return [case["scope_line"]] if case["scope_line"] else ["L1", "L2", "L3"]


def estimate_impact(df, case, report, verification=None, assumptions=None, lookback_days=14):
    a = {**DEFAULTS, **(assumptions or {})}
    cpd = cost_per_defect(a)
    lines = _scope_lines(case)
    as_of = pd.Timestamp(case["as_of"])
    dtype, target = case["defect_type"], case["target_rate"]

    # cost already accrued in the look-back window (excess over the acceptable rate)
    w = df[(df["timestamp"] >= as_of - pd.Timedelta(days=lookback_days)) & (df["timestamp"] < as_of) & (df["line"].isin(lines))]
    defects = int((w["defect_type"] == dtype).sum())
    excess = max(0.0, defects - target * len(w))
    boards_per_day = len(w) / lookback_days if lookback_days else 0

    out = {
        "assumptions": a,
        "cost_per_defect": round(cpd, 2),
        "window_days": lookback_days,
        "window_defects": defects,
        "window_excess_defects": round(excess, 1),
        "window_cost": round(excess * cpd, 0),
        "boards_per_day": round(boards_per_day, 0),
    }

    # investigation time saved (measured agent runtime vs. the manual-effort assumption)
    machine_seconds = sum(t["seconds"] for t in (report or {}).get("trace", []))
    hours_saved = max(0.0, a["manual_hours"] - machine_seconds / 3600)
    out["investigation"] = {
        "manual_hours_assumed": a["manual_hours"],
        "agent_seconds_measured": round(machine_seconds, 1),
        "hours_saved": round(hours_saved, 2),
        "value_saved": round(hours_saved * a["engineer_rate"], 0),
    }

    # savings once the fix is verified
    out["savings"] = None
    if verification and verification.get("verdict") in ("VERIFIED", "PARTIAL"):
        drop = max(0.0, verification["before"]["rate"] - verification["after"]["rate"])
        prevented_month = drop * boards_per_day * 30
        out["savings"] = {
            "rate_before": verification["before"]["rate"],
            "rate_after": verification["after"]["rate"],
            "monthly_cost_before": round(verification["before"]["rate"] * boards_per_day * 30 * cpd, 0),
            "monthly_cost_after": round(verification["after"]["rate"] * boards_per_day * 30 * cpd, 0),
            "defects_prevented_per_month": round(prevented_month, 0),
            "monthly_saving": round(prevented_month * cpd, 0),
            "annual_saving": round(prevented_month * cpd * 12, 0),
        }
    return out


def money(x, currency="₹"):
    x = float(x)
    if abs(x) >= 1e7:
        return f"{currency}{x / 1e7:.2f} Cr"
    if abs(x) >= 1e5:
        return f"{currency}{x / 1e5:.2f} L"
    return f"{currency}{x:,.0f}"

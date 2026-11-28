"""Step 4d: Verification agent - did the corrective action actually work?

Deterministic, no LLM. Compares the defect rate in equal windows before and after
the fix, tests significance, and (when the problem was on one line) checks the
OTHER lines as a control so we don't credit the fix for a plant-wide improvement.
"""
import pandas as pd
from scipy.stats import chi2_contingency

LINES = ["L1", "L2", "L3"]
MIN_AFTER_DAYS = 3


def _rate(df, defect_type, start, end, lines):
    w = df[(df["timestamp"] >= start) & (df["timestamp"] < end) & (df["line"].isin(lines))]
    n = len(w)
    d = int((w["defect_type"] == defect_type).sum())
    return d, n, (d / n if n else 0.0)


def verify_fix(df, defect_type, scope_line, fix_date, as_of, window_days=7, target_rate=0.01):
    fix, asof = pd.Timestamp(fix_date), pd.Timestamp(as_of)
    after_end = min(fix + pd.Timedelta(days=window_days), asof)
    after_days = (after_end - fix).days
    lines = [scope_line] if scope_line else LINES

    if after_days < MIN_AFTER_DAYS:
        return {"verdict": "TOO_EARLY", "detail": f"Only {after_days} day(s) of data after the fix; need {MIN_AFTER_DAYS}+.",
                "fix_date": fix.date().isoformat()}

    # equal-length windows: same number of days before as after
    before_start = fix - pd.Timedelta(days=after_days)
    d0, n0, r0 = _rate(df, defect_type, before_start, fix, lines)
    d1, n1, r1 = _rate(df, defect_type, fix, after_end, lines)
    reduction = (1 - r1 / r0) if r0 > 0 else 0.0
    p = chi2_contingency([[d0, n0 - d0], [d1, n1 - d1]])[1] if (d0 + d1) > 0 else 1.0

    control = None
    if scope_line:
        others = [l for l in LINES if l != scope_line]
        c0 = _rate(df, defect_type, before_start, fix, others)
        c1 = _rate(df, defect_type, fix, after_end, others)
        control = {"lines": others, "rate_before": round(c0[2], 4), "rate_after": round(c1[2], 4),
                   "reduction": round((1 - c1[2] / c0[2]) if c0[2] > 0 else 0.0, 3)}

    target_met = r1 <= target_rate
    if control and control["reduction"] >= 0.5 and control["rate_before"] >= 0.01:
        verdict = "INCONCLUSIVE"
        detail = "Control lines improved just as much, so the fix cannot be credited."
    elif reduction >= 0.5 and p < 0.01 and target_met:
        verdict = "VERIFIED"
        detail = "Significant drop and target met."
    elif reduction >= 0.5 and p < 0.01:
        verdict = "PARTIAL"
        detail = "Significant drop but still above target."
    elif reduction >= 0.2 and p < 0.05:
        verdict = "PARTIAL"
        detail = "Modest significant improvement; consider further action."
    else:
        verdict = "NOT_EFFECTIVE"
        detail = "No significant improvement; reopen the investigation."

    daily = df[(df["timestamp"] >= before_start) & (df["timestamp"] < after_end) & (df["line"].isin(lines))]
    daily = daily.groupby(daily["timestamp"].dt.date)["defect_type"].apply(lambda s: round(float((s == defect_type).mean()), 4))

    return {
        "verdict": verdict, "detail": detail,
        "fix_date": fix.date().isoformat(), "days_compared": after_days,
        "before": {"defects": d0, "boards": n0, "rate": round(r0, 4)},
        "after": {"defects": d1, "boards": n1, "rate": round(r1, 4)},
        "reduction": round(reduction, 3), "p_value": float(f"{p:.2e}"),
        "target_rate": target_rate, "target_met": target_met,
        "control": control,
        "daily_rate": [[str(d), r] for d, r in daily.items()],
    }

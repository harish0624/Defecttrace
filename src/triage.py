"""Step 3b: Triage agent.

Watches the inspection stream "as of" a moment in time and opens investigation
cases for defect types running above target. Deterministic on purpose: an alarm
must be reproducible. The LLM only gets involved after a case exists.

If the same defect type is high on several lines, that is ONE case with
scope_line = None (a plant-wide / material signal). If it is high on only one
line, the case is scoped to that line (a machine / process signal).
"""
import pandas as pd

LINES = ["L1", "L2", "L3"]
DEFECT_TYPES = ["SOLDER_BRIDGING", "MISSING_COMPONENT", "COLD_SOLDER_JOINT", "COMPONENT_MISALIGNMENT"]
TARGET_RATE = 0.01        # 1% per defect type = acceptable
ALARM_FACTOR = 2.0        # alarm when the recent rate is 2x target
MIN_DEFECTS = 8           # ...and at least this many defects (avoid noise)


def detect_cases(df, as_of, window_days=3):
    end = pd.Timestamp(as_of)
    start = end - pd.Timedelta(days=window_days)
    w = df[(df["timestamp"] >= start) & (df["timestamp"] < end)]

    cases = []
    for dt in DEFECT_TYPES:
        per_line = []
        for line in LINES:
            sub = w[w["line"] == line]
            n = len(sub)
            d = int((sub["defect_type"] == dt).sum())
            rate = d / n if n else 0.0
            if d >= MIN_DEFECTS and rate >= ALARM_FACTOR * TARGET_RATE:
                per_line.append({"line": line, "defects": d, "boards": n, "rate": round(rate, 4),
                                 "excess_defects": round(d - TARGET_RATE * n, 1)})
        if per_line:
            cases.append({
                "defect_type": dt,
                "affected_lines": [p["line"] for p in per_line],
                "scope_line": per_line[0]["line"] if len(per_line) == 1 else None,
                "per_line": per_line,
                "severity": round(sum(p["excess_defects"] for p in per_line), 1),
                "as_of": end.isoformat(),
                "window_days": window_days,
                "target_rate": TARGET_RATE,
            })

    cases.sort(key=lambda c: c["severity"], reverse=True)
    for i, c in enumerate(cases, 1):
        c["case_id"] = f"CASE-{end:%Y%m%d}-{i}"
        c["priority"] = i
    return cases

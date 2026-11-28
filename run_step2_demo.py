"""Run from the project root:  python run_step2_demo.py"""
import pandas as pd

from src.data_loader import load_all
from src.tools import rank_factors, stratified_check, daily_rate

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 20)

df, tables = load_all()
START = pd.Timestamp("2026-09-01")
day = lambda n: START + pd.Timedelta(days=n)
COLS = ["condition", "n_boards", "defects", "rate_in", "rate_out", "rel_risk", "p_value"]


def show(title, res):
    print(f"\n=== {title} ===")
    print(res[COLS].to_string(index=False, formatters={"p_value": "{:.1e}".format}))


# Scenario 1: investigate L2 bridging "as of" day 30 (before the fix on day 45)
show("L2 SOLDER_BRIDGING, days 0-30", rank_factors(df, "SOLDER_BRIDGING", line="L2", end=day(30)))

print("\n--- Confounder check: is operator O3 really risky? (controlling for shift) ---")
r = stratified_check(df, "SOLDER_BRIDGING", "operator_id == 'O3'", by="shift", line="L2", end=day(30))
print(r["verdict"]); print(r["strata"][["shift", "n_boards", "rate_in", "rate_out", "rel_risk"]])

print("\n--- Same check for stencil age (controlling for shift) ---")
r = stratified_check(df, "SOLDER_BRIDGING", "stencil_age_hrs >= 36", by="shift", line="L2", end=day(30))
print(r["verdict"]); print(r["strata"][["shift", "n_boards", "rate_in", "rate_out", "rel_risk"]])

# Scenario 2: missing components, all lines, days 30-38 (bad batch in use)
show("MISSING_COMPONENT, days 30-38", rank_factors(df, "MISSING_COMPONENT", start=day(30), end=day(38)))

print("\n--- Is it supplier S3, or just batch B-009? Test B-009 within each supplier ---")
r = stratified_check(df, "MISSING_COMPONENT", "batch_id == 'B-009'", by="supplier_id", start=day(30), end=day(38))
print(r["verdict"]); print(r["strata"][["supplier_id", "n_boards", "rate_in", "rate_out", "rel_risk"]])

print("\n--- Remove B-009 boards and re-scan: does supplier S3 still look bad? ---")
no_bad = df[df["batch_id"] != "B-009"]
res = rank_factors(no_bad, "MISSING_COMPONENT", start=day(30), end=day(38))
print("Nothing significant left -> S3 was only a proxy for B-009" if res.empty else res[COLS])

# Red herrings: scan bridging across ALL lines (days 0-30)
show("SOLDER_BRIDGING all lines, days 0-30", rank_factors(df, "SOLDER_BRIDGING", end=day(30)))

# Scenario 3: L3 cold joints, days 40-49 (heater degraded)
show("L3 COLD_SOLDER_JOINT, days 40-49", rank_factors(df, "COLD_SOLDER_JOINT", line="L3", start=day(40), end=day(49)))

# Verification curve
print("\n--- L2 bridging daily rate around the fix (day 45) ---")
d = daily_rate(df, "SOLDER_BRIDGING", line="L2")
print(d.iloc[40:51].to_string())

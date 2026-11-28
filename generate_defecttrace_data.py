#!/usr/bin/env python3
"""
DefectTrace AI - synthetic SMT line dataset generator.

Generates linked tables (CSV) with PLANTED root causes, red herrings, and
post-fix periods so agents can find causes AND verify the fix worked.

Usage:
    pip install numpy pandas
    python generate_defecttrace_data.py --out data --seed 42

Tables written to --out:
    inspections.csv        one row per inspected board (AOI result + defect)
    machine_params.csv     hourly process parameters per line (join: param_id)
    component_batches.csv  critical-component batches (join: batch_id)
    suppliers.csv          supplier master data
    operators_shifts.csv   operator master data
    past_cases.csv         historical cases with root cause + CAPA (agent memory)
    capa_log.csv           corrective actions taken during the window (verification)
    ground_truth.json      the planted answers (for EVALUATION ONLY - never feed to agents)
"""
import argparse
import json
import os

import numpy as np
import pandas as pd

LINES = ["L1", "L2", "L3"]
START = pd.Timestamp("2026-09-01 00:00")

# ---- Planted events (day index from START) -------------------------------
FIX_L2_DAY = 45          # RC1: stencil schedule + squeegee calibration on L2
BAD_BATCH = "B-009"      # RC2: bad capacitor batch from supplier S3
BAD_BATCH_QUARANTINE_DAY = 40
L3_DEGRADE_START = 35    # RC3: reflow zone-4 heater degradation on L3
L3_DEGRADE_RAMP_DAYS = 7
L3_FIX_DAY = 50

OPERATORS = ["O1", "O2", "O3", "O4", "O5", "O6"]
RED_HERRING_OPERATOR = "O3"   # mostly works L2 night shift -> correlated, NOT causal


def shift_of(hour: int) -> str:
    if 6 <= hour < 14:
        return "Morning"
    if 14 <= hour < 22:
        return "Evening"
    return "Night"


# ---- Master tables ---------------------------------------------------------
def build_suppliers() -> pd.DataFrame:
    return pd.DataFrame(
        [
            ("S1", "Nexus Components", "Malaysia", 120, 0.97),
            ("S2", "Orion Passives", "Taiwan", 150, 0.95),
            ("S3", "Kestrel Electronics", "China", 210, 0.91),  # slightly worse history (red herring)
            ("S4", "Auralink Micro", "Japan", 90, 0.98),
            ("S5", "Vantage Parts", "India", 180, 0.93),
        ],
        columns=["supplier_id", "name", "country", "historical_ppm", "on_time_rate"],
    )


def build_batches() -> pd.DataFrame:
    # B-001 .. B-014, one new batch every 5 days starting day -10
    suppliers = ["S1", "S2", "S3", "S4", "S1", "S5", "S2", "S3", "S3", "S4", "S1", "S2", "S5", "S3"]
    rows = []
    for i, sup in enumerate(suppliers):
        day = -10 + 5 * i
        rows.append(
            (
                f"B-{i + 1:03d}",
                "CAP-0402-100nF",
                sup,
                (START + pd.Timedelta(days=day)).date().isoformat(),
                50000,
            )
        )
    return pd.DataFrame(rows, columns=["batch_id", "component", "supplier_id", "received_date", "qty"])


def build_operators() -> pd.DataFrame:
    names = ["Arun", "Meena", "Ravi", "Divya", "Karthik", "Sneha"]
    return pd.DataFrame(
        {
            "operator_id": OPERATORS,
            "name": names,
            "experience_years": [8, 5, 3, 6, 2, 4],
        }
    )


# ---- Hourly machine parameters ----------------------------------------------
def build_params(rng: np.random.Generator, days: int) -> pd.DataFrame:
    hours = pd.date_range(START, periods=days * 24, freq="h")
    rows = []
    for line in LINES:
        age = 0.0
        for i, ts in enumerate(hours):
            day = i / 24.0
            shift = shift_of(ts.hour)

            # Stencil age: L2 is only changed every 60h before the fix (the problem)
            reset = 60 if (line == "L2" and day < FIX_L2_DAY) else 24
            age += 1
            if age >= reset:
                age = 0.0

            # Squeegee pressure drifts with stencil wear on L2 pre-fix
            if line == "L2" and day < FIX_L2_DAY:
                pressure = 6.0 + 0.03 * age + rng.normal(0, 0.25)
            else:
                pressure = 6.0 + rng.normal(0, 0.2)

            # Reflow: L3 zone-4 heater degrades, then is replaced
            progress = 0.0
            if line == "L3" and L3_DEGRADE_START <= day < L3_FIX_DAY:
                progress = min(1.0, (day - L3_DEGRADE_START) / L3_DEGRADE_RAMP_DAYS)
            peak = 245 + rng.normal(0, 1.5) - 9 * progress
            zone4 = 230 + rng.normal(0, 1.5) - 11 * progress

            # Operator assignment (daily per line/shift)
            if line == "L2" and shift == "Night" and rng.random() < 0.85:
                operator = RED_HERRING_OPERATOR
            else:
                operator = rng.choice(OPERATORS)

            humidity = 50 + (8 if shift == "Night" else 0) + rng.normal(0, 4)

            rows.append(
                (
                    f"{line}-{i:05d}",
                    ts,
                    line,
                    shift,
                    operator,
                    round(age, 1),
                    round(pressure, 3),
                    round(peak, 2),
                    round(zone4, 2),
                    round(80 + rng.normal(0, 0.5), 2),
                    round(abs(rng.normal(12, 5)), 1),
                    round(humidity, 1),
                    round(24 + rng.normal(0, 1.0), 1),
                )
            )
    return pd.DataFrame(
        rows,
        columns=[
            "param_id", "timestamp", "line", "shift", "operator_id",
            "stencil_age_hrs", "squeegee_pressure_kgf", "reflow_peak_temp_c",
            "reflow_zone4_temp_c", "belt_speed_cm_min", "placement_offset_um",
            "humidity_pct", "ambient_temp_c",
        ],
    )


# ---- Batch usage -------------------------------------------------------------
def assign_batches(rng, timestamps, batches: pd.DataFrame) -> list:
    recv = pd.to_datetime(batches["received_date"]).values
    ids = batches["batch_id"].tolist()
    quarantine_ts = START + pd.Timedelta(days=BAD_BATCH_QUARANTINE_DAY)
    chosen = []
    for ts in timestamps:
        newest = int(np.searchsorted(recv, np.datetime64(ts), side="right")) - 1
        newest = max(newest, 0)
        idx = newest if (rng.random() < 0.6 or newest == 0) else newest - 1
        # quarantined batch is pulled from use
        while ids[idx] == BAD_BATCH and ts >= quarantine_ts and idx > 0:
            idx -= 1
        chosen.append(ids[idx])
    return chosen


# ---- Inspections ---------------------------------------------------------------
def build_inspections(rng, params: pd.DataFrame, batches: pd.DataFrame, boards_per_hour: int):
    idx = params.index.repeat(boards_per_hour)
    base = params.loc[idx].reset_index(drop=True)
    n = len(base)

    minutes = rng.integers(0, 60, n)
    seconds = rng.integers(0, 60, n)
    base["timestamp"] = base["timestamp"] + pd.to_timedelta(minutes, unit="m") + pd.to_timedelta(seconds, unit="s")
    base = base.sort_values("timestamp").reset_index(drop=True)
    base["board_id"] = [f"PCB-{i + 1:06d}" for i in range(n)]
    base["batch_id"] = assign_batches(rng, base["timestamp"], batches)

    age = base["stencil_age_hrs"].values
    press = base["squeegee_pressure_kgf"].values
    peak = base["reflow_peak_temp_c"].values
    offset = base["placement_offset_um"].values
    night = (base["shift"] == "Night").values
    bad_batch = (base["batch_id"] == BAD_BATCH).values

    # RC1: bridging when stencil old AND pressure high, worse on night shift
    p_bridge = 0.003 + 0.07 * ((age > 36) & (press > 7.0)) * np.where(night, 1.3, 1.0)
    # RC2: missing components from the bad batch
    p_missing = 0.003 + 0.10 * bad_batch
    # RC3: cold joints when peak temp falls below spec
    p_cold = 0.003 + np.where(peak < 240, np.minimum(0.03 + 0.01 * (240 - peak), 0.15), 0)
    # background misalignment (weakly tied to placement offset)
    p_misal = 0.004 + 0.01 * (offset > 25)

    u = rng.random((n, 4))
    hit = np.stack([u[:, 0] < p_bridge, u[:, 1] < p_missing, u[:, 2] < p_cold, u[:, 3] < p_misal], axis=1)
    types = np.array(["SOLDER_BRIDGING", "MISSING_COMPONENT", "COLD_SOLDER_JOINT", "COMPONENT_MISALIGNMENT"])
    first = hit.argmax(axis=1)
    defect = np.where(hit.any(axis=1), types[first], "NONE")

    prefix = {"SOLDER_BRIDGING": "U", "MISSING_COMPONENT": "C", "COLD_SOLDER_JOINT": "J", "COMPONENT_MISALIGNMENT": "R"}
    loc = [f"{prefix[d]}{rng.integers(1, 60)}" if d != "NONE" else "" for d in defect]

    out = pd.DataFrame(
        {
            "board_id": base["board_id"],
            "timestamp": base["timestamp"],
            "line": base["line"],
            "shift": base["shift"],
            "operator_id": base["operator_id"],
            "batch_id": base["batch_id"],
            "param_id": base["param_id"],
            "aoi_result": np.where(defect == "NONE", "PASS", "FAIL"),
            "defect_type": defect,
            "defect_location": loc,
        }
    )
    return out


# ---- Memory / CAPA ----------------------------------------------------------------
def build_past_cases() -> pd.DataFrame:
    rows = [
        ("PC-001", "2026-03-12", "L1", "SOLDER_BRIDGING", "Worn stencil apertures beyond 40h use with elevated squeegee pressure",
         "Replace stencil every 24h; recalibrate squeegee pressure to 6.0 kgf", "Effective: bridging rate fell 82% in 7 days"),
        ("PC-002", "2026-04-02", "L3", "MISSING_COMPONENT", "Feeder tape jam on pick-and-place station 2",
         "Replace feeder, add pre-shift feeder check", "Effective"),
        ("PC-003", "2026-04-28", "L2", "COLD_SOLDER_JOINT", "Reflow oven zone-3 thermocouple drift",
         "Recalibrate thermocouple, add weekly profile check", "Effective"),
        ("PC-004", "2026-05-19", "L1", "MISSING_COMPONENT", "Capacitor batch with damaged reel packaging from supplier",
         "Quarantine batch, raise supplier 8D, switch to alternate batch", "Effective: defect rate returned to baseline in 3 days"),
        ("PC-005", "2026-06-10", "L3", "COMPONENT_MISALIGNMENT", "Nozzle wear on placement head 3",
         "Replace nozzle, add nozzle inspection to PM schedule", "Effective"),
        ("PC-006", "2026-06-30", "L2", "SOLDER_BRIDGING", "Solder paste viscosity change after exceeding open-jar time",
         "Enforce paste open-time limit, retrain operators", "Partially effective"),
        ("PC-007", "2026-07-22", "L3", "COLD_SOLDER_JOINT", "Reflow heater element failure in zone 4",
         "Replace heater element, add zone-temperature alarm", "Effective: peak temp back in spec"),
        ("PC-008", "2026-08-14", "L1", "COMPONENT_MISALIGNMENT", "Fiducial camera calibration drift",
         "Recalibrate vision system, add monthly calibration", "Effective"),
    ]
    return pd.DataFrame(rows, columns=["case_id", "date", "line", "defect_type", "root_cause", "capa_taken", "outcome"])


def build_capa_log() -> pd.DataFrame:
    d = lambda day: (START + pd.Timedelta(days=day)).date().isoformat()
    rows = [
        ("CAPA-101", d(BAD_BATCH_QUARANTINE_DAY), "ALL", "Quarantine batch " + BAD_BATCH + " and raise supplier S3 corrective request", "Procurement/Quality"),
        ("CAPA-102", d(FIX_L2_DAY), "L2", "Reduce stencil change interval to 24h and recalibrate squeegee pressure to 6.0 kgf", "Production/Maintenance"),
        ("CAPA-103", d(L3_FIX_DAY), "L3", "Replace reflow zone-4 heater element", "Maintenance"),
    ]
    return pd.DataFrame(rows, columns=["capa_id", "date", "line", "action", "owner_team"])


def ground_truth() -> dict:
    d = lambda day: (START + pd.Timedelta(days=day)).date().isoformat()
    return {
        "note": "EVALUATION ONLY - do not expose to the agents",
        "root_causes": [
            {"id": "RC1", "defect": "SOLDER_BRIDGING", "line": "L2",
             "cause": "stencil_age_hrs > 36 AND squeegee_pressure_kgf > 7.0; amplified on night shift",
             "fix_date": d(FIX_L2_DAY)},
            {"id": "RC2", "defect": "MISSING_COMPONENT", "batch": BAD_BATCH, "supplier": "S3",
             "cause": "bad capacitor batch; other S3 batches are fine", "quarantine_date": d(BAD_BATCH_QUARANTINE_DAY)},
            {"id": "RC3", "defect": "COLD_SOLDER_JOINT", "line": "L3",
             "cause": "reflow zone-4 heater degradation (peak temp < 240C)",
             "degradation_start": d(L3_DEGRADE_START), "fix_date": d(L3_FIX_DAY)},
        ],
        "red_herrings": [
            "Operator O3 is correlated with L2 bridging only because O3 mostly works L2 night shift",
            "Humidity is higher at night, so it correlates with bridging but is not causal",
            "Supplier S3 has worse history overall, but only batch B-009 is actually bad",
        ],
    }


# ---- Main ------------------------------------------------------------------------------
def generate(out="data", seed=42, days=60, boards_per_hour=8):
    """Write all tables to `out` and return the inspections frame. Importable (used by the benchmark)."""
    rng = np.random.default_rng(seed)
    os.makedirs(out, exist_ok=True)

    batches = build_batches()
    params = build_params(rng, days)
    insp = build_inspections(rng, params, batches, boards_per_hour)

    insp.to_csv(f"{out}/inspections.csv", index=False)
    params.to_csv(f"{out}/machine_params.csv", index=False)
    batches.to_csv(f"{out}/component_batches.csv", index=False)
    build_suppliers().to_csv(f"{out}/suppliers.csv", index=False)
    build_operators().to_csv(f"{out}/operators_shifts.csv", index=False)
    build_past_cases().to_csv(f"{out}/past_cases.csv", index=False)
    build_capa_log().to_csv(f"{out}/capa_log.csv", index=False)
    with open(f"{out}/ground_truth.json", "w") as f:
        json.dump(ground_truth(), f, indent=2)
    return insp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--boards-per-hour", type=int, default=8)
    args = ap.parse_args()
    insp = generate(args.out, args.seed, args.days, args.boards_per_hour)

    # ---- sanity checks so you can trust the planted signals ----
    insp["day"] = (insp["timestamp"] - START).dt.days
    insp["fail"] = insp["aoi_result"].eq("FAIL")
    print(f"Boards: {len(insp):,} | overall defect rate: {insp['fail'].mean():.2%}")
    print("\nDefects by type:\n", insp["defect_type"].value_counts().to_string())

    l2 = insp[insp["line"] == "L2"]
    b = l2["defect_type"].eq("SOLDER_BRIDGING")
    print(f"\nRC1 L2 bridging rate  before fix: {b[l2['day'] < FIX_L2_DAY].mean():.2%} | after: {b[l2['day'] >= FIX_L2_DAY].mean():.2%}")

    m = insp["defect_type"].eq("MISSING_COMPONENT")
    print(f"RC2 missing-component rate  bad batch: {m[insp['batch_id'] == BAD_BATCH].mean():.2%} | other batches: {m[insp['batch_id'] != BAD_BATCH].mean():.2%}")

    l3 = insp[insp["line"] == "L3"]
    c = l3["defect_type"].eq("COLD_SOLDER_JOINT")
    window = (l3["day"] >= L3_DEGRADE_START + 3) & (l3["day"] < L3_FIX_DAY)
    print(f"RC3 L3 cold-joint rate  degraded window: {c[window].mean():.2%} | after fix: {c[l3['day'] >= L3_FIX_DAY].mean():.2%}")
    print(f"\nWritten to ./{args.out}/")


if __name__ == "__main__":
    main()

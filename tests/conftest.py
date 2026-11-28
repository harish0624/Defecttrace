"""Shared fixtures for DefectTrace unit tests.

Builds a small but realistic synthetic DataFrame so every test is fully
deterministic and needs no real CSV files or LLM key.
"""
import math
import random

import numpy as np
import pandas as pd
import pytest

# ── reproducibility ────────────────────────────────────────────────────────
SEED = 42
rng = random.Random(SEED)
np.random.seed(SEED)

LINES = ["L1", "L2", "L3"]
SHIFTS = ["day", "night"]
OPERATORS = ["O1", "O2", "O3"]
BATCHES = ["B001", "B002", "B003"]
SUPPLIERS = {"B001": "S1", "B002": "S1", "B003": "S2"}
DEFECT_TYPES = [
    "SOLDER_BRIDGING",
    "MISSING_COMPONENT",
    "COLD_SOLDER_JOINT",
    "COMPONENT_MISALIGNMENT",
]

N_BOARDS = 3000  # enough for statistical tests


def _make_df(n=N_BOARDS, inject_defect=True):
    """Synthetic inspection + process-params DataFrame.

    When *inject_defect* is True, batch B003 on L2 has a significantly
    elevated SOLDER_BRIDGING rate so the triage/evidence agents fire.
    """
    rows = []
    base_ts = pd.Timestamp("2026-10-01")
    for i in range(n):
        line = rng.choice(LINES)
        shift = rng.choice(SHIFTS)
        op = rng.choice(OPERATORS)
        batch = rng.choice(BATCHES)
        supplier = SUPPLIERS[batch]
        ts = base_ts + pd.Timedelta(hours=i * 24 / n * 14)  # spread over 14 days

        # Inject a real signal: batch B003 on L2 has 20% SOLDER_BRIDGING
        if inject_defect and batch == "B003" and line == "L2":
            defect_type = "SOLDER_BRIDGING" if rng.random() < 0.20 else "OK"
        else:
            # background rate: 1 % (at target)
            defect_type = rng.choice(DEFECT_TYPES) if rng.random() < 0.01 else "OK"

        rows.append(
            {
                "board_id": f"BRD-{i:05d}",
                "timestamp": ts,
                "line": line,
                "shift": shift,
                "operator_id": op,
                "batch_id": batch,
                "supplier_id": supplier,
                "param_id": f"PM-{i % 50:03d}",
                "aoi_result": "FAIL" if defect_type != "OK" else "PASS",
                "defect_type": defect_type,
                # process params
                "stencil_age_hrs": rng.gauss(50, 20),
                "squeegee_pressure_kgf": rng.gauss(10, 1.5),
                "reflow_peak_temp_c": rng.gauss(245, 5),
                "reflow_zone4_temp_c": rng.gauss(230, 4),
                "placement_offset_um": rng.gauss(0, 30),
                "humidity_pct": rng.gauss(50, 8),
                "belt_speed_cm_min": rng.gauss(60, 5),
            }
        )
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df


def _make_case(defect_type="SOLDER_BRIDGING", line="L2"):
    return {
        "case_id": "CASE-20261015-1",
        "defect_type": defect_type,
        "affected_lines": [line] if line else ["L1", "L2"],
        "scope_line": line,
        "severity": 10.0,
        "as_of": "2026-10-15T00:00:00",
        "window_days": 3,
        "target_rate": 0.01,
        "per_line": [{"line": line or "L1", "defects": 25, "boards": 300, "rate": 0.083,
                      "excess_defects": 22.0}],
        "priority": 1,
    }


def _make_past_cases():
    return pd.DataFrame(
        [
            {
                "case_id": "PC-001",
                "date": pd.Timestamp("2026-09-01"),
                "line": "L2",
                "defect_type": "SOLDER_BRIDGING",
                "root_cause": "Stencil age exceeded limit; solder paste clogged apertures.",
                "capa_taken": "Replace stencil every 24h; recalibrate squeegee pressure.",
                "outcome": "Defect rate dropped from 15% to 0.8% in 7 days.",
            },
            {
                "case_id": "PC-002",
                "date": pd.Timestamp("2026-08-15"),
                "line": "L1",
                "defect_type": "MISSING_COMPONENT",
                "root_cause": "Bad batch B999 from supplier S3.",
                "capa_taken": "Quarantine batch B999; raise supplier corrective-action.",
                "outcome": "Issue resolved after batch swap.",
            },
        ]
    )


# ── pytest fixtures ────────────────────────────────────────────────────────
@pytest.fixture(scope="session")
def df():
    return _make_df()


@pytest.fixture(scope="session")
def df_no_signal():
    """DataFrame with only background (1 %) defect rate – nothing should alarm."""
    return _make_df(inject_defect=False)


@pytest.fixture(scope="session")
def case(df):
    return _make_case()


@pytest.fixture(scope="session")
def past_cases():
    return _make_past_cases()


@pytest.fixture(scope="session")
def minimal_pack():
    """A minimal evidence pack that all downstream agents can consume."""
    return {
        "case_id": "CASE-20261015-1",
        "defect_type": "SOLDER_BRIDGING",
        "scope": "L2",
        "affected_lines": ["L2"],
        "window": {"start": "2026-10-01T00:00:00", "end": "2026-10-15T00:00:00"},
        "boards_in_window": 500,
        "target_rate": 0.01,
        "defects_of_type_in_window": 40,
        "recent_rate_by_line": {"L2": 0.08},
        "daily_rate_trend": [["2026-10-10", 0.08], ["2026-10-11", 0.09]],
        "suspect_factors": [
            {
                "rank": 1,
                "factor": "batch_id",
                "condition": "batch_id == 'B003'",
                "boards_in_group": 250,
                "defects_in_group": 35,
                "defect_rate_in_group": 0.14,
                "defect_rate_elsewhere": 0.005,
                "relative_risk": 28.0,
                "p_value": 1e-20,
                "robustness": "robust",
                "confounder_checks": [
                    {"controlled_for": "shift", "verdict": "survives",
                     "median_rel_risk": 25.0, "strata_used": 2},
                    {"controlled_for": "line", "verdict": "survives",
                     "median_rel_risk": 24.0, "strata_used": 1},
                ],
            },
            {
                "rank": 2,
                "factor": "stencil_age_hrs",
                "condition": "stencil_age_hrs >= 80.000",
                "boards_in_group": 100,
                "defects_in_group": 10,
                "defect_rate_in_group": 0.10,
                "defect_rate_elsewhere": 0.008,
                "relative_risk": 12.5,
                "p_value": 1e-10,
                "robustness": "robust",
                "confounder_checks": [
                    {"controlled_for": "shift", "verdict": "survives",
                     "median_rel_risk": 11.0, "strata_used": 2},
                ],
            },
            {
                "rank": 3,
                "factor": "shift",
                "condition": "shift == 'night'",
                "boards_in_group": 150,
                "defects_in_group": 8,
                "defect_rate_in_group": 0.053,
                "defect_rate_elsewhere": 0.03,
                "relative_risk": 1.8,
                "p_value": 0.04,
                "robustness": "likely_confounded",
                "confounder_checks": [
                    {"controlled_for": "batch_id == 'B003'", "verdict": "disappears",
                     "median_rel_risk": 1.1, "strata_used": 2},
                ],
            },
        ],
    }

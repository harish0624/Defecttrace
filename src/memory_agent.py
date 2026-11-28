"""Step 4a: Memory agent - "have similar defects occurred before?"

Deterministic retrieval over past_cases.csv: same defect type is required, then
cases score higher if they happened on an affected line or their root cause/CAPA
text mentions the physical mechanism behind our robust suspect factors.
The Hypothesis and CAPA agents receive the matches and may reuse what worked.
"""

import re

import pandas as pd

MECHANISM_TERMS = {
    "stencil_age_hrs": ["stencil"],
    "squeegee_pressure_kgf": ["squeegee", "stencil", "paste"],
    "reflow_peak_temp_c": ["reflow", "heater", "thermocouple"],
    "reflow_zone4_temp_c": ["reflow", "heater", "thermocouple"],
    "placement_offset_um": ["nozzle", "fiducial", "placement", "vision"],
    "belt_speed_cm_min": ["belt", "conveyor"],
    "humidity_pct": ["humidity", "paste"],
    "batch_id": ["batch", "reel", "supplier"],
    "supplier_id": ["batch", "reel", "supplier"],
}


def find_similar_cases(past_cases, case, pack, top_k=3):
    cand = past_cases[(past_cases["defect_type"] == case["defect_type"])
                      & (past_cases["date"] < pd.Timestamp(case["as_of"]))]   # no peeking at the future
    lines = set(case["affected_lines"])
    terms, entities = set(), set()
    for f in pack["suspect_factors"]:
        if f["robustness"] == "robust":
            terms.update(MECHANISM_TERMS.get(f["factor"], []))
            m = re.search(r"==\s*'([^']+)'", f["condition"])
            if m:                      # a specific batch / supplier / operator named in the evidence
                entities.add(m.group(1).lower())

    scored = []
    for _, row in cand.iterrows():
        text = f"{row['root_cause']} {row['capa_taken']}".lower()
        matched = sorted(t for t in terms if t in text)
        same_entity = sorted(e for e in entities if e in text)
        score = 3 * len(matched) + (2 if row["line"] in lines else 0) + 5 * len(same_entity)
        if score > 0:
            scored.append({
                "case_id": row["case_id"],
                "date": row["date"].date().isoformat(),
                "line": row["line"],
                "root_cause": row["root_cause"],
                "capa_taken": row["capa_taken"],
                "outcome": row["outcome"],
                "match_score": score,
                "matched_terms": matched + same_entity,
            })
    scored.sort(key=lambda c: c["match_score"], reverse=True)
    return scored[:top_k]

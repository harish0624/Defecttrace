"""Evidence-based confidence score (0-92) for a root-cause hypothesis.

Computed from the statistics, NOT from the LLM, so it varies with the strength of the evidence
and every point can be traced:

  Effect size           /20   how much higher the defect rate is inside the suspect group
  Statistical strength  /15   how unlikely the pattern is by chance (p-value)
  Sample support        /10   how many defects the group actually contains
  Robustness            /20   share of confounder checks the factor survived
  Coverage              /25   share of ALL defects of this type that the hypothesis explains
  Corroboration         /10   +5 independent supporting factors, +5 similar past case (same mechanism)

The LLM may LOWER the score if it distrusts the evidence, but can never raise it.
"""
import math

CAP = 92
FAMILY = {"reflow_peak_temp_c": "reflow", "reflow_zone4_temp_c": "reflow"}


def _check_stats(factors):
    tested = [c for f in factors for c in f["confounder_checks"] if c["verdict"] in ("survives", "disappears")]
    survived = sum(1 for c in tested if c["verdict"] == "survives")
    return survived, len(tested)


def score_hypothesis(pack, supporting, similar=None):
    known = {f["condition"]: f for f in pack["suspect_factors"]}
    facs = [known[c] for c in supporting if c in known and known[c]["robustness"] != "likely_confounded"]
    if not facs:
        facs = [known[c] for c in supporting if c in known]
    if not facs:
        return {"score": 0, "components": [], "coverage": 0.0}
    primary = max(facs, key=lambda f: f["relative_risk"])

    rr = primary["relative_risk"]
    p = max(primary["p_value"], 1e-300)
    defects = primary["defects_in_group"]
    total_defects = max(pack.get("defects_of_type_in_window", 0), 1)
    coverage = min(1.0, max(f["defects_in_group"] for f in facs) / total_defects)
    survived, tested = _check_stats(facs)
    independent = len({FAMILY.get(f["factor"], f["factor"]) for f in facs}) >= 2
    past = bool(similar) and bool(similar[0].get("matched_terms"))

    effect = min(20.0, 3.3 * math.log2(max(rr, 1.0)))        # full marks only near 64x
    strength = min(15.0, 0.5 * -math.log10(p))               # full marks only near p = 1e-30
    sample = min(10.0, 4.0 * math.log10(max(defects, 1)))    # full marks near 300 defects
    robust = 20.0 * survived / tested if tested else 6.0
    cover = 25.0 * coverage
    corro = (5.0 if independent else 0.0) + (5.0 if past else 0.0)

    components = [
        {"name": "Effect size", "points": round(effect, 1), "max": 20,
         "note": f"defect rate {(rr if rr <= 50 else 50):.0f}x{'+' if rr > 50 else ''} higher than elsewhere"},
        {"name": "Statistical strength", "points": round(strength, 1), "max": 15,
         "note": f"p-value {primary['p_value']:.1e}"},
        {"name": "Sample support", "points": round(sample, 1), "max": 10,
         "note": f"{defects} defects in the suspect group"},
        {"name": "Robustness", "points": round(robust, 1), "max": 20,
         "note": (f"survived {survived} of {tested} confounder checks" if tested else "no confounder check had enough data")},
        {"name": "Coverage", "points": round(cover, 1), "max": 25,
         "note": f"explains {coverage:.0%} of the {total_defects} defects of this type"},
        {"name": "Corroboration", "points": round(corro, 1), "max": 10,
         "note": ("independent factors agree" if independent else "single factor family")
                 + ("; similar past case with the same mechanism" if past else "; no matching past case")},
    ]
    total = min(CAP, round(effect + strength + sample + robust + cover + corro))
    return {"score": int(total), "components": components, "coverage": round(coverage, 3)}

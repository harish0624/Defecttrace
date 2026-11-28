"""Step 4b: Hypothesis agent - turns the evidence pack into ranked, confidence-scored root causes.

The LLM does the reasoning and writing. CODE enforces the guardrails afterwards:
- every supporting factor must exist in the evidence pack (no invented evidence)
- confidence is capped by statistical robustness (a confounded factor can never score high)
- the traceable evidence table is attached by code from the pack, not written by the LLM
If the LLM is unavailable, a rule-based fallback produces the same structure.
"""
import json
import math

from src import llm
from src.dashboard import describe
from src.confidence import score_hypothesis

SYSTEM = """You are the Root-Cause Analysis agent in a manufacturing quality platform for SMT PCB assembly lines.
You receive an EVIDENCE PACK computed by deterministic statistics, plus similar PAST CASES.

Rules:
1. Use ONLY facts in the evidence pack. Never invent numbers, machines, parts, batches or dates. Quote numbers exactly as given.
2. Factors with robustness "likely_confounded" are NOT root causes. Put them in ruled_out and explain why using their confounder_checks.
3. Factors that are "collinear_proxy" of each other measure the same physical thing: merge them into ONE hypothesis.
4. Association is not proof. "confidence" is your own 0-100 judgement of how much to trust the evidence. Do not default to round numbers like 85 or 90: the system computes an evidence score from the statistics and uses yours only to LOWER it if you distrust the evidence.
5. Each hypothesis must name a physical mechanism an engineer can check on the line, and one concrete validation step.
6. Cite a past case only if its root cause genuinely matches; otherwise use null.
7. If evidence is weak or two hypotheses are close, set needs_human_review to true.

Return ONLY JSON with this shape:
{
 "summary": "2 sentences: what happened and the most likely cause",
 "hypotheses": [
  {"title": "short name",
   "root_cause": "mechanism in plain engineering language",
   "supporting_factors": ["<condition string copied exactly from the evidence pack>"],
   "confidence": 0-100,
   "confidence_reasoning": "one sentence",
   "evidence": ["short sentence quoting numbers from the pack"],
   "validation_step": "what an engineer should check to confirm",
   "similar_past_case": "case_id or null"}
 ],
 "ruled_out": [{"factor": "<condition string>", "reason": "why it is not causal"}],
 "needs_human_review": true or false
}"""


def _compact_pack(pack):
    """Trim the pack for the prompt (keep numbers, drop verbose fields)."""
    p = dict(pack)
    p["daily_rate_trend"] = [r for _, r in pack["daily_rate_trend"]]
    return p


def _factor_lookup(pack):
    return {f["condition"]: f for f in pack["suspect_factors"]}


def _evidence_table(pack, conditions):
    known = _factor_lookup(pack)
    return [{
        "condition": c,
        "boards": known[c]["boards_in_group"],
        "defects": known[c]["defects_in_group"],
        "rate_in_group": known[c]["defect_rate_in_group"],
        "rate_elsewhere": known[c]["defect_rate_elsewhere"],
        "relative_risk": known[c]["relative_risk"],
        "p_value": known[c]["p_value"],
        "robustness": known[c]["robustness"],
    } for c in conditions]


def validate_and_enrich(pack, out, similar=None):
    """Apply guardrails to the LLM output. Returns (clean_output, issues)."""
    known = _factor_lookup(pack)
    issues, hyps, moved = [], [], []

    for h in out.get("hypotheses", []):
        asked = [c for c in h.get("supporting_factors", []) if isinstance(c, str)]
        good = [c for c in asked if c in known]
        for c in asked:
            if c not in known:
                issues.append(f"Dropped unknown evidence reference: {c!r}")
        if not good:
            issues.append(f"Removed hypothesis with no valid evidence: {h.get('title')!r}")
            continue

        robust = any(known[c]["robustness"] == "robust" for c in good)
        if all(known[c]["robustness"] == "likely_confounded" for c in good):
            # every supporting factor is a proxy/confounded -> this is not a root cause
            for c in good:
                lost = [k["controlled_for"] for k in known[c]["confounder_checks"] if k["verdict"] == "disappears"]
                moved.append({"factor": c, "reason": "Effect disappears when controlling for: " + "; ".join(lost[:3])})
            issues.append(f"Moved {h.get('title')!r} to ruled out (all supporting factors confounded)")
            continue
        cap = 92 if robust else 35
        scored = score_hypothesis(pack, good, similar)
        det = scored["score"]
        try:
            llm_conf = int(round(float(h.get("confidence"))))
        except (TypeError, ValueError):
            llm_conf = None
        conf = det if llm_conf is None else min(det, llm_conf + 10)   # the LLM may lower, never raise
        clamped = max(0, min(conf, cap))
        if llm_conf is not None and llm_conf + 10 < det:
            issues.append(f"LLM lowered confidence for {h.get('title')!r}: evidence score {det} -> {clamped}")
        elif clamped != conf:
            issues.append(f"Confidence for {h.get('title')!r} capped {conf} -> {clamped} (robustness limit)")

        hyps.append({
            "title": str(h.get("title", "Untitled hypothesis")),
            "root_cause": str(h.get("root_cause", "")),
            "supporting_factors": good,
            "confidence": clamped,
            "confidence_evidence": det,
            "confidence_llm": llm_conf,
            "confidence_breakdown": scored["components"],
            "coverage": scored["coverage"],
            "confidence_reasoning": str(h.get("confidence_reasoning", "")),
            "evidence": [str(e) for e in h.get("evidence", [])][:5],
            "evidence_table": _evidence_table(pack, good),
            "validation_step": str(h.get("validation_step", "")),
            "similar_past_case": h.get("similar_past_case") or None,
        })

    hyps.sort(key=lambda h: h["confidence"], reverse=True)
    for i, h in enumerate(hyps, 1):
        h["rank"] = i

    ruled = [r for r in out.get("ruled_out", []) if isinstance(r, dict) and r.get("factor") in known]
    seen = {r["factor"] for r in ruled}
    ruled += [m for m in moved if m["factor"] not in seen]

    review = bool(out.get("needs_human_review"))
    if not hyps or hyps[0]["confidence"] < 60 or (len(hyps) > 1 and hyps[0]["confidence"] - hyps[1]["confidence"] < 10):
        review = True

    return {"summary": str(out.get("summary", "")), "hypotheses": hyps, "ruled_out": ruled,
            "needs_human_review": review}, issues


def fallback_hypotheses(pack):
    """Rule-based version of the same output (no LLM). Used if every LLM option fails."""
    robust = [f for f in pack["suspect_factors"] if f["robustness"] == "robust"]
    ruled = []
    for f in pack["suspect_factors"]:
        if f["robustness"] == "likely_confounded":
            lost = [c["controlled_for"] for c in f["confounder_checks"] if c["verdict"] == "disappears"]
            ruled.append({"factor": f["condition"],
                          "reason": "Effect disappears when controlling for: " + "; ".join(lost[:3])})
    hyps = []
    if robust:
        conds = [f["condition"] for f in robust]
        top_rr = max(f["relative_risk"] for f in robust)
        hyps.append({
            "title": f"{pack['defect_type'].replace('_', ' ').title()} linked to " +
                     ", ".join(f"{d[0]} {d[2]}" for d in (describe(c) for c in conds)),
            "root_cause": "Process/material condition statistically linked to the defect and robust to confounder checks.",
            "supporting_factors": conds,
            "confidence": None,
            "confidence_reasoning": f"Robust to all confounder checks; top relative risk {top_rr}.",
            "evidence": [f"{f['condition']}: defect rate {f['defect_rate_in_group']:.1%} vs {f['defect_rate_elsewhere']:.1%} elsewhere"
                         for f in robust],
            "validation_step": "Inspect the equipment/material named in the conditions on the affected line(s).",
            "similar_past_case": None,
        })
    out = {"summary": f"{pack['defect_type']} is above target on {', '.join(pack['affected_lines'])}.",
           "hypotheses": hyps, "ruled_out": ruled, "needs_human_review": True}
    return out


def generate_hypotheses(pack, similar_cases, use_llm=True):
    """Returns (result, meta). meta says which engine answered and any guardrail issues."""
    if use_llm:
        prompt = ("EVIDENCE PACK:\n" + json.dumps(_compact_pack(pack)) +
                  "\n\nSIMILAR PAST CASES:\n" + json.dumps(similar_cases))
        try:
            raw = llm.ask_json(prompt, system=SYSTEM)
            result, issues = validate_and_enrich(pack, raw, similar_cases)
            if result["hypotheses"]:
                return result, {"engine": llm.last_model_used, "guardrail_issues": issues}
            issues.append("LLM produced no valid hypotheses; using rule-based fallback")
        except Exception as e:  # noqa: BLE001 - any LLM/parse failure falls back
            issues = [f"LLM failed ({type(e).__name__}); using rule-based fallback"]
    else:
        issues = []
    result, more = validate_and_enrich(pack, fallback_hypotheses(pack), similar_cases)
    return result, {"engine": "rule-based fallback", "guardrail_issues": issues + more}

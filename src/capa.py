"""Step 4c: CAPA agent - corrective & preventive action orchestration.

The LLM drafts the actions. CODE then validates the owner team, attaches a
measurable success metric, routes each action to the right system and creates a
ticket. Every ticket starts as PENDING_APPROVAL: nothing is executed without an
engineer's sign-off (human-in-the-loop).
"""
import json
import re

from src import llm

TEAMS = {
    "Production": {"system": "MES change request", "prefix": "PRD"},
    "Maintenance": {"system": "CMMS work order", "prefix": "MNT"},
    "Procurement": {"system": "Supplier action / quarantine", "prefix": "SCM"},
    "Quality": {"system": "QMS non-conformance (NCR/8D)", "prefix": "QMS"},
}
ACTION_TYPES = {"containment", "corrective", "preventive"}

SYSTEM = """You are the CAPA (Corrective and Preventive Action) planning agent for an SMT electronics factory.
You receive the top root-cause hypothesis, the evidence behind it, and similar past cases with the CAPA that worked.

Rules:
1. Plan 3-5 actions. Include at least one "containment" (stop more bad boards now), one "corrective" (fix the cause) and one "preventive" (stop recurrence).
2. owner_team must be exactly one of: Production, Maintenance, Procurement, Quality.
3. Be specific: use machines, lines, batches and thresholds that appear in the evidence (e.g. the batch id, the temperature or stencil-age cut-off). Do not invent identifiers.
4. If a past case CAPA matches the cause, reuse it and say so in the rationale.
5. Each action has a success_metric the system can verify later from inspection data.
6. priority is P1 (do today), P2 (this week) or P3 (this month).

Return ONLY JSON:
{
 "plan_summary": "one sentence",
 "actions": [
  {"type": "containment|corrective|preventive",
   "description": "specific instruction",
   "owner_team": "Production|Maintenance|Procurement|Quality",
   "priority": "P1|P2|P3",
   "rationale": "one sentence linking the action to the evidence",
   "notify_message": "one-line message to the owning team"}
 ],
 "success_metric": {"check_after_days": 7, "target_rate": 0.01}
}"""


def _fallback_plan(case, hypothesis):
    conds = " ".join(hypothesis["supporting_factors"])
    line = case["scope_line"] or ", ".join(case["affected_lines"])
    if "batch_id" in conds or "supplier_id" in conds:
        m = re.search(r"batch_id == '([^']+)'", conds)
        batch = m.group(1) if m else "the suspect batch"
        acts = [
            ("containment", f"Quarantine component batch {batch} and pull it from all feeders.", "Procurement", "P1"),
            ("containment", f"Run 100% AOI review on boards built with batch {batch}.", "Quality", "P1"),
            ("corrective", f"Raise a supplier corrective-action request for batch {batch}.", "Procurement", "P2"),
            ("preventive", "Add incoming-inspection sampling for this component class.", "Quality", "P3"),
        ]
    elif "reflow" in conds:
        acts = [
            ("containment", f"Hold and re-inspect recent boards from {line}; check reflow zone-4 heater and thermocouple.", "Maintenance", "P1"),
            ("corrective", f"Replace or recalibrate the reflow zone-4 heater element on {line}.", "Maintenance", "P1"),
            ("preventive", "Add a zone-temperature alarm and a weekly reflow profile check.", "Quality", "P3"),
        ]
    elif "stencil" in conds or "squeegee" in conds:
        acts = [
            ("containment", f"Change the stencil on {line} now and inspect the last shift's boards.", "Production", "P1"),
            ("corrective", f"Cut the stencil change interval on {line} to 24h and recalibrate squeegee pressure to nominal.", "Production", "P1"),
            ("preventive", "Add an SPC alarm on stencil age and squeegee pressure drift.", "Quality", "P3"),
        ]
    else:
        acts = [
            ("containment", f"Increase inspection sampling on {line}.", "Quality", "P1"),
            ("corrective", "Engineer to verify the equipment or material named in the evidence.", "Maintenance", "P2"),
            ("preventive", "Review process controls for the flagged factor.", "Quality", "P3"),
        ]
    return {
        "plan_summary": "Rule-based CAPA plan derived from the top hypothesis.",
        "actions": [{"type": t, "description": d, "owner_team": o, "priority": p,
                     "rationale": "Derived from the top-ranked supporting factors.",
                     "notify_message": d} for t, d, o, p in acts],
        "success_metric": {"check_after_days": 7, "target_rate": case["target_rate"]},
    }


def _finalize(case, plan):
    """Validate the LLM plan and turn it into routed tickets."""
    issues, actions = [], []
    counters = {}
    for a in plan.get("actions", [])[:5]:
        team = a.get("owner_team")
        if team not in TEAMS:
            issues.append(f"Unknown team {team!r} re-routed to Quality")
            team = "Quality"
        atype = a.get("type") if a.get("type") in ACTION_TYPES else "corrective"
        prio = a.get("priority") if a.get("priority") in ("P1", "P2", "P3") else "P2"
        counters[team] = counters.get(team, 0) + 1
        suffix = int(case["case_id"][9:13] or 1000) + counters[team]   # MMDD of the case + running number
        actions.append({
            "ticket_id": f"{TEAMS[team]['prefix']}-{suffix}",
            "type": atype,
            "description": str(a.get("description", "")),
            "owner_team": team,
            "system": TEAMS[team]["system"],
            "priority": prio,
            "rationale": str(a.get("rationale", "")),
            "notify_message": str(a.get("notify_message", "")),
            "status": "PENDING_APPROVAL",
        })
    kinds = {a["type"] for a in actions}
    for needed in ACTION_TYPES - kinds:
        issues.append(f"Plan has no {needed} action")

    sm = plan.get("success_metric") or {}
    try:
        days = max(3, min(int(sm.get("check_after_days", 7)), 14))
    except (TypeError, ValueError):
        days = 7
    try:
        target = float(sm.get("target_rate", case["target_rate"]))
    except (TypeError, ValueError):
        target = case["target_rate"]
    target = min(target, case["target_rate"])

    return {
        "plan_summary": str(plan.get("plan_summary", "")),
        "actions": actions,
        "success_metric": {"defect_type": case["defect_type"], "scope": case["scope_line"] or "all lines",
                           "target_rate": target, "check_after_days": days},
        "requires_human_approval": True,
    }, issues


def plan_capa(case, pack, hypotheses, similar_cases, use_llm=True):
    """Returns (capa_plan, meta). Uses the top hypothesis only."""
    if not hypotheses["hypotheses"]:
        return {"plan_summary": "No credible hypothesis: escalate to a quality engineer.", "actions": [],
                "success_metric": None, "requires_human_approval": True}, {"engine": "none", "guardrail_issues": []}
    top = hypotheses["hypotheses"][0]

    if use_llm:
        prompt = ("TOP HYPOTHESIS:\n" + json.dumps({k: top[k] for k in
                  ("title", "root_cause", "supporting_factors", "confidence", "evidence", "validation_step")}) +
                  "\n\nCASE:\n" + json.dumps({k: case[k] for k in ("defect_type", "affected_lines", "scope_line", "target_rate")}) +
                  "\n\nSIMILAR PAST CASES:\n" + json.dumps(similar_cases))
        try:
            raw = llm.ask_json(prompt, system=SYSTEM)
            plan, issues = _finalize(case, raw)
            if plan["actions"]:
                return plan, {"engine": llm.last_model_used, "guardrail_issues": issues}
            issues.append("LLM returned no actions; using rule-based plan")
        except Exception as e:  # noqa: BLE001
            issues = [f"LLM failed ({type(e).__name__}); using rule-based plan"]
    else:
        issues = []
    plan, more = _finalize(case, _fallback_plan(case, top))
    return plan, {"engine": "rule-based fallback", "guardrail_issues": issues + more}

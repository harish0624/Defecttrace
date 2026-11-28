"""DefectTrace AI - Streamlit demo.   Run:  streamlit run app.py"""
import inspect
import json
import uuid

import altair as alt
import pandas as pd
import streamlit as st

from src import llm
from src.data_loader import load_all
from src.triage import detect_cases
from src.orchestrator import run_investigation, find_logged_fix, run_verification, REPORT_DIR
from src.dashboard import dashboard_html, compute_verified
from src.learning import learned_cases, learned_count, save_learned_case, reset_learned, with_learned
from src.memory_agent import find_similar_cases
from src.impact import estimate_impact, money, DEFAULTS as IMPACT_DEFAULTS
from src.report_8d import build_8d_report
from src.benchmark import run_benchmark, load_saved as load_saved_benchmark
from src.theme import inject_css, brand_html, hero_html, timeline_html, confidence_html, pill

st.set_page_config(page_title="DefectTrace AI", page_icon="🔎", layout="wide", initial_sidebar_state="expanded")
inject_css()

# Streamlit renamed use_container_width -> width="stretch"; support both old and new versions.
BTN_W = {"width": "stretch"} if "width" in inspect.signature(st.button).parameters else {"use_container_width": True}
CHART_W = {"width": "stretch"} if "width" in inspect.signature(st.altair_chart).parameters else {"use_container_width": True}
START = pd.Timestamp("2026-09-01")

SCENARIOS = {
    "Custom day": None,
    "Day 30 - recurring bridging on Line 2": 30,
    "Day 34 - missing components on all lines": 34,
    "Day 44 - cold joints on Line 3": 44,
}
ROBUSTNESS = {"robust": "✅ robust", "likely_confounded": "⚠️ confounded", "untested": "➖ untested"}


@st.cache_data(show_spinner="Loading production data...")
def get_data():
    return load_all()


def fmt_rr(rr):
    return f"{rr:.1f}x" if rr <= 50 else ">50x"


def pct(x):
    return f"{x:.1%}"


df, tables = get_data()
SID = st.session_state.setdefault("sid", uuid.uuid4().hex[:12])   # one learning memory per visitor
tables = with_learned(tables, SID)


def fixed_verification(rep, approvals, n=7):
    """Verification of the logged fix with a fixed window (used by the impact and report tab)."""
    if not rep or not any(v == "APPROVED" for v in approvals.values()):
        return None, None
    fx = find_logged_fix(tables, rep["case"])
    if fx is None:
        return None, None
    fd = pd.Timestamp(fx["date"])
    return fx, run_verification(df, rep["case"], fd, fd + pd.Timedelta(days=n), window_days=n)


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.markdown(brand_html(), unsafe_allow_html=True)

    scenario = st.selectbox("Demo scenario", list(SCENARIOS))
    preset = SCENARIOS[scenario]
    day = st.slider("Production day to investigate (as of)", 1, 59, preset or 30, disabled=preset is not None)
    as_of = START + pd.Timedelta(days=day)
    st.caption(f"Investigating as of **{as_of:%d %b %Y}**. The agents cannot see anything after this moment.")

    has_key = bool(llm._get_key("GEMINI_API_KEY") or llm._get_key("GROQ_API_KEY"))
    has_cache = llm.CACHE_DIR.exists() and any(llm.CACHE_DIR.glob("*.json"))
    use_llm = st.toggle("Use LLM agents", value=has_key or has_cache, disabled=not (has_key or has_cache))
    if not has_key and has_cache:
        st.caption("Replaying recorded LLM answers (no API key needed). New questions fall back to rule-based agents.")
    elif not has_key:
        st.caption("No API key found, so rule-based agents are used.")

    cases = detect_cases(df, as_of)
    case_idx = 0
    if cases:
        case_labels = [f"#{c['priority']} {c['defect_type'].replace('_', ' ').title()} ({', '.join(c['affected_lines'])})" for c in cases]
        case_idx = st.selectbox("Open case", range(len(cases)), format_func=lambda i: case_labels[i])
    run = st.button("▶ Run investigation", type="primary", disabled=not cases, **BTN_W)

    saved = REPORT_DIR / f"{cases[case_idx]['case_id']}.json" if cases else None
    if saved is not None and saved.exists():
        if st.button("⏪ Load saved report (no API call)", **BTN_W):
            st.session_state["report"] = json.loads(saved.read_text(encoding="utf-8"))
            st.session_state["approvals"] = {}

with st.sidebar.expander("Case memory"):
    st.caption(f"{len(tables['past_cases'])} cases in memory, {learned_count(SID)} learned from verified fixes.")
    if learned_count(SID) and st.button("Reset learned memory"):
        reset_learned(SID)
        st.rerun()

# ------------------------------------------------------------------ run
if run:
    st.session_state["approvals"] = {}
    with st.status("Agents are investigating...", expanded=True) as status:
        report = run_investigation(df, tables, as_of, case_index=case_idx, use_llm=use_llm,
                                   on_step=lambda agent, msg: st.write(f"**{agent}** - {msg}"))
        status.update(label="Investigation complete", state="complete", expanded=False)
    st.session_state["report"] = report

report = st.session_state.get("report")

# ------------------------------------------------------------------ header
_ok = bool(report) and report.get("status") == "OK"
st.markdown(hero_html(as_of, cases[case_idx] if cases else None,
                      report["engines"]["hypothesis"] if _ok else ("LLM agents" if use_llm else "rule-based agents")),
            unsafe_allow_html=True)
if not cases:
    st.success(f"No defect type is above target as of {as_of:%d %b %Y}. All lines are within limits.")
    st.stop()

case = cases[case_idx]
if report and report.get("status") == "OK" and report["case"]["as_of"] != case["as_of"]:
    st.info("The report below is for an earlier selection. Click **Run investigation** to update it.")

tab_dash, tab_incident, tab_invest, tab_capa, tab_verify, tab_impact, tab_bench = st.tabs(
    ["Dashboard", "1. Incident", "2. Investigation", "3. Corrective actions", "4. Verification",
     "5. Impact & 8D report", "6. Benchmark"])

# ------------------------------------------------------------------ dashboard
with tab_dash:
    dash_report = report if (report and report.get("status") == "OK" and report["case"]["as_of"] == case["as_of"]
                             and report["case"]["case_id"] == case["case_id"]) else None
    dash_approvals = st.session_state.get("approvals", {}) if dash_report else {}
    verified = compute_verified(df, tables, dash_report, dash_approvals)
    st.markdown(dashboard_html(df, tables, cases, case_idx, as_of, dash_report, dash_approvals, verified),
                unsafe_allow_html=True)
    if dash_report is None:
        st.caption("Click **Run investigation** in the sidebar to fill in the root-cause confidence and actions.")

# ------------------------------------------------------------------ tab 1: incident
with tab_incident:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Defect type", case["defect_type"].replace("_", " ").title())
    c2.metric("Lines affected", ", ".join(case["affected_lines"]))
    worst = max(p["rate"] for p in case["per_line"])
    c3.metric("Worst recent rate", pct(worst), delta=f"target {pct(case['target_rate'])}", delta_color="off")
    c4.metric("Severity (excess defects)", case["severity"])

    hist = df[df["timestamp"] < as_of].copy()
    hist["hit"] = hist["defect_type"] == case["defect_type"]
    daily = hist.groupby([hist["timestamp"].dt.normalize().rename("date"), "line"])["hit"].mean().reset_index(name="rate")
    lines = alt.Chart(daily).mark_line().encode(
        x=alt.X("date:T", title=None), y=alt.Y("rate:Q", title="Daily defect rate", axis=alt.Axis(format="%")),
        color=alt.Color("line:N", title="Line"))
    target = alt.Chart(pd.DataFrame({"y": [case["target_rate"]]})).mark_rule(color="green", strokeDash=[6, 4]).encode(y="y:Q")
    st.altair_chart(lines + target, **CHART_W)
    st.caption(f"Daily {case['defect_type'].replace('_', ' ').lower()} rate per line; green dashed line = target.")

    st.subheader("All open cases (triage priority)")
    st.dataframe(pd.DataFrame([{
        "Priority": c["priority"], "Case": c["case_id"], "Defect": c["defect_type"],
        "Lines": ", ".join(c["affected_lines"]),
        "Scope": c["scope_line"] or "plant-wide (material signal)", "Severity": c["severity"]} for c in cases]),
        hide_index=True)

# ------------------------------------------------------------------ tab 2: investigation
with tab_invest:
    if not report or report.get("status") != "OK":
        st.info("Click **Run investigation** in the sidebar.")
    else:
        hyp, pack = report["hypotheses"], report["evidence_pack"]
        st.subheader(report["case"]["case_id"])
        st.markdown(hyp["summary"])
        st.caption(f"Hypothesis engine: {report['engines']['hypothesis']}")
        if hyp["needs_human_review"]:
            st.warning("The evidence is not conclusive enough to act automatically. An engineer should review before approving actions.")

        st.markdown("#### Agent activity")
        st.markdown(timeline_html(report["trace"]), unsafe_allow_html=True)

        st.markdown("#### Ranked root-cause hypotheses")
        for h in hyp["hypotheses"]:
            with st.container(border=True):
                st.markdown(f"##### #{h['rank']}  {h['title']}")
                st.markdown(confidence_html(h), unsafe_allow_html=True)
                st.markdown(f"**Mechanism:** {h['root_cause']}")
                if h["confidence_reasoning"]:
                    st.caption(h["confidence_reasoning"])
                st.dataframe(pd.DataFrame([{
                    "Evidence (condition)": e["condition"], "Boards": e["boards"], "Defects": e["defects"],
                    "Rate in group": pct(e["rate_in_group"]), "Rate elsewhere": pct(e["rate_elsewhere"]),
                    "Rel. risk": fmt_rr(e["relative_risk"]), "p-value": f"{e['p_value']:.1e}",
                    "Robustness": ROBUSTNESS.get(e["robustness"], e["robustness"])} for e in h["evidence_table"]]),
                    hide_index=True)
                for line in h["evidence"]:
                    st.markdown(f"- {line}")
                st.markdown(f"**Validate on the line:** {h['validation_step']}")
                if h["similar_past_case"]:
                    match = next((c for c in report["similar_past_cases"] if c["case_id"] == h["similar_past_case"]), None)
                    if match:
                        st.info(f"**Seen before ({match['case_id']}, {match['date']}):** {match['root_cause']}. "
                                f"Action taken: {match['capa_taken']}. Outcome: {match['outcome']}.")

        if hyp["ruled_out"]:
            st.markdown("#### Ruled out as non-causal")
            for r in hyp["ruled_out"]:
                st.markdown(f"- ❌ `{r['factor']}`: {r['reason']}")

        with st.expander("All suspect factors and confounder checks"):
            st.dataframe(pd.DataFrame([{
                "#": f["rank"], "Condition": f["condition"], "Rate in group": pct(f["defect_rate_in_group"]),
                "Rate elsewhere": pct(f["defect_rate_elsewhere"]), "Rel. risk": fmt_rr(f["relative_risk"]),
                "p-value": f"{f['p_value']:.1e}", "Robustness": ROBUSTNESS.get(f["robustness"], f["robustness"])}
                for f in pack["suspect_factors"]]), hide_index=True)
            for f in pack["suspect_factors"]:
                st.markdown(f"**{f['condition']}**")
                st.dataframe(pd.DataFrame(f["confounder_checks"]), hide_index=True)

        if report["guardrail_issues"]:
            with st.expander(f"Guardrail log ({len(report['guardrail_issues'])})"):
                for i in report["guardrail_issues"]:
                    st.markdown(f"- {i}")

        st.download_button("Download full report (JSON)", json.dumps(report, indent=1, default=str),
                           file_name=f"{report['case']['case_id']}.json", mime="application/json")

# ------------------------------------------------------------------ tab 3: CAPA
with tab_capa:
    if not report or report.get("status") != "OK":
        st.info("Run an investigation first.")
    else:
        capa = report["capa"]
        approvals = st.session_state.setdefault("approvals", {})
        st.markdown(capa["plan_summary"])
        st.caption(f"Plan engine: {report['engines']['capa']}. Nothing is executed without engineer approval.")
        if capa["actions"] and st.button("Approve all actions"):
            for a in capa["actions"]:
                approvals[a["ticket_id"]] = "APPROVED"
            st.rerun()

        for a in capa["actions"]:
            tid = a["ticket_id"]
            state = approvals.get(tid, "PENDING_APPROVAL")
            with st.container(border=True):
                c1, c2, c3 = st.columns([1.3, 4, 2.2])
                c1.markdown(f'<div class="tk">{tid}</div>{pill(a["priority"], a["priority"].lower())}{pill(a["type"], a["type"])}',
                            unsafe_allow_html=True)
                c2.markdown(a["description"])
                c2.caption(f"Why: {a['rationale']}")
                c3.markdown(f"**{a['owner_team']}**")
                c3.caption(a["system"])
                if state == "PENDING_APPROVAL":
                    b1, b2 = c3.columns(2)
                    if b1.button("Approve", key=f"ap_{tid}"):
                        approvals[tid] = "APPROVED"
                        st.rerun()
                    if b2.button("Reject", key=f"rj_{tid}"):
                        approvals[tid] = "REJECTED"
                        st.rerun()
                elif state == "APPROVED":
                    c3.success("Approved")
                    c3.caption(f"Sent to {a['owner_team']}: {a['notify_message']}")
                else:
                    c3.error("Rejected")

        sm = capa.get("success_metric")
        if sm:
            st.markdown(f"**Success metric:** {sm['defect_type'].replace('_', ' ').lower()} on {sm['scope']} "
                        f"at or below {pct(sm['target_rate'])} within {sm['check_after_days']} days of the fix.")

# ------------------------------------------------------------------ tab 4: verification
with tab_verify:
    if not report or report.get("status") != "OK":
        st.info("Run an investigation first.")
    elif not any(v == "APPROVED" for v in st.session_state.get("approvals", {}).values()):
        st.info("Approve at least one action in the **Corrective actions** tab. Verification starts once a fix has been executed.")
    else:
        fix = find_logged_fix(tables, report["case"])
        if fix is None:
            st.warning("No executed fix was found in the demo CAPA log for this case.")
        else:
            fix_date = pd.Timestamp(fix["date"])
            st.caption(f"Demo simulation: engineers executed {fix['capa_id']} on {fix_date:%d %b %Y}: {fix['action']}")
            n = st.slider("Evaluate N days after the fix", 1, 10, 7)
            v = run_verification(df, report["case"], fix_date, fix_date + pd.Timedelta(days=n), window_days=n)

            if v["verdict"] == "TOO_EARLY":
                st.info(v["detail"])
            else:
                banner = {"VERIFIED": st.success, "PARTIAL": st.warning, "INCONCLUSIVE": st.warning,
                          "NOT_EFFECTIVE": st.error}[v["verdict"]]
                banner(f"**{v['verdict'].replace('_', ' ')}**: {v['detail']}")
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Before the fix", pct(v["before"]["rate"]))
                m1.caption(f"{v['before']['defects']} defects / {v['before']['boards']:,} boards")
                m2.metric("After the fix", pct(v["after"]["rate"]))
                m2.caption(f"{v['after']['defects']} defects / {v['after']['boards']:,} boards")
                m3.metric("Reduction", f"{v['reduction']:.0%}")
                m3.caption(f"p = {v['p_value']:.1e}")
                m4.metric("Target met", "Yes" if v["target_met"] else "No")
                m4.caption(f"target {pct(v['target_rate'])}")
                if v["control"]:
                    c = v["control"]
                    st.caption(f"Control lines {', '.join(c['lines'])}: {pct(c['rate_before'])} before, {pct(c['rate_after'])} after "
                               "(they did not improve, so the drop is credited to the fix)."
                               if c["reduction"] < 0.5 else
                               f"Control lines {', '.join(c['lines'])} also improved ({pct(c['rate_before'])} to {pct(c['rate_after'])}).")
                else:
                    st.caption("The problem was plant-wide, so there are no unaffected lines to use as a control.")

                dr = pd.DataFrame(v["daily_rate"], columns=["date", "rate"])
                dr["date"] = pd.to_datetime(dr["date"])
                chart = alt.Chart(dr).mark_line(point=True).encode(
                    x=alt.X("date:T", title=None), y=alt.Y("rate:Q", title="Daily defect rate", axis=alt.Axis(format="%")))
                fix_rule = alt.Chart(pd.DataFrame({"date": [fix_date]})).mark_rule(color="red", strokeDash=[6, 4]).encode(x="date:T")
                tgt_rule = alt.Chart(pd.DataFrame({"y": [v["target_rate"]]})).mark_rule(color="green", strokeDash=[2, 2]).encode(y="y:Q")
                st.altair_chart(chart + fix_rule + tgt_rule, **CHART_W)
                st.caption("Red dashed line = fix executed. Green dotted line = target.")
                if v["verdict"] == "NOT_EFFECTIVE":
                    st.error("The case would be reopened automatically for a new investigation.")

                if v["verdict"] == "VERIFIED":
                    st.divider()
                    st.markdown("#### Learning loop")
                    lc_id = "LC-" + report["case"]["case_id"].replace("CASE-", "")
                    if lc_id in set(learned_cases(SID)["case_id"]):
                        st.success(f"Saved to case memory as {lc_id}.")
                        future = dict(report["case"], as_of=(pd.Timestamp(report["case"]["as_of"]) + pd.Timedelta(days=40)).isoformat())
                        hit = find_similar_cases(tables["past_cases"], future, report["evidence_pack"], top_k=1)
                        if hit:
                            st.info(f"If {report['case']['defect_type'].replace('_', ' ').lower()} recurs, the Memory agent will retrieve "
                                    f"**{hit[0]['case_id']}**: {hit[0]['root_cause']}. {hit[0]['outcome']}")
                    else:
                        st.caption("Store this verified root cause and the fix that worked, so future investigations can reuse them.")
                        if st.button("Save verified case to memory"):
                            save_learned_case(report, st.session_state.get("approvals", {}), v, SID)
                            st.rerun()


# ------------------------------------------------------------------ tab 5: impact & 8D report
with tab_impact:
    if not report or report.get("status") != "OK":
        st.info("Run an investigation first.")
    else:
        approvals = st.session_state.get("approvals", {})
        with st.expander("Cost assumptions (editable; these are assumptions, not plant data)"):
            c1, c2, c3 = st.columns(3)
            rework = c1.number_input("Rework cost per defective board", 0.0, 100000.0, IMPACT_DEFAULTS["rework_cost"], 50.0)
            scrap = c2.slider("Share of defective boards scrapped", 0, 100, int(IMPACT_DEFAULTS["scrap_fraction"] * 100)) / 100
            board = c3.number_input("Cost of a scrapped board", 0.0, 1000000.0, IMPACT_DEFAULTS["board_cost"], 100.0)
            c4, c5 = st.columns(2)
            hours = c4.number_input("Manual investigation time (hours)", 0.0, 200.0, IMPACT_DEFAULTS["manual_hours"], 0.5)
            rate = c5.number_input("Engineer cost per hour", 0.0, 100000.0, IMPACT_DEFAULTS["engineer_rate"], 50.0)
        assumptions = {"rework_cost": rework, "scrap_fraction": scrap, "board_cost": board,
                       "manual_hours": hours, "engineer_rate": rate}

        fix, ver = fixed_verification(report, approvals)
        imp = estimate_impact(df, report["case"], report, ver, assumptions)
        cur = imp["assumptions"]["currency"]

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Cost of the problem (14 days)", money(imp["window_cost"], cur))
        m1.caption(f"{imp['window_excess_defects']} excess defects")
        m2.metric("Investigation time saved", f"{imp['investigation']['hours_saved']} h")
        m2.caption(f"agents took {imp['investigation']['agent_seconds_measured']} s (vs {imp['investigation']['manual_hours_assumed']} h assumed manual)")
        if imp["savings"]:
            s = imp["savings"]
            m3.metric("Estimated monthly saving", money(s["monthly_saving"], cur))
            m3.caption(f"{s['defects_prevented_per_month']:.0f} defects prevented per month")
            m4.metric("Estimated annual saving", money(s["annual_saving"], cur))
            cost = pd.DataFrame({"Period": ["Before the fix", "After the fix"],
                                 "Monthly cost": [s["monthly_cost_before"], s["monthly_cost_after"]]})
            st.altair_chart(alt.Chart(cost).mark_bar(size=60).encode(
                x=alt.X("Period:N", sort=None, title=None), y=alt.Y("Monthly cost:Q", title=f"Monthly cost of defects ({cur})"),
                color=alt.Color("Period:N", legend=None, scale=alt.Scale(domain=["Before the fix", "After the fix"], range=["#ef4444", "#22c55e"]))), **CHART_W)
        else:
            m3.metric("Estimated monthly saving", "-")
            m4.metric("Estimated annual saving", "-")
            st.info("Approve the actions in the **Corrective actions** tab to see the savings from the verified fix.")
        st.caption("Savings = (defect rate before - after) x boards per day x 30 x cost per defect. "
                   f"One defect costs {cur}{imp['cost_per_defect']:,.0f} with the assumptions above.")

        st.divider()
        st.markdown("#### 8D problem-solving report")
        st.caption("Word document with the problem description, containment, root cause, corrective and preventive actions, "
                   "verification, impact and sign-off blocks. It is a draft for engineers to review.")
        lc_id = "LC-" + report["case"]["case_id"].replace("CASE-", "")
        if st.button("Generate 8D report"):
            st.session_state["report_8d"] = (report["case"]["case_id"], build_8d_report(
                report, verification=ver, fix=fix, approvals=approvals, impact=imp,
                learned=lc_id in set(learned_cases(SID)["case_id"])))
        saved_8d = st.session_state.get("report_8d")
        if saved_8d and saved_8d[0] == report["case"]["case_id"]:
            st.download_button("Download 8D report (.docx)", saved_8d[1], file_name=f"8D_{report['case']['case_id']}.docx",
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

# ------------------------------------------------------------------ tab 6: benchmark
with tab_bench:
    st.markdown("#### Does the pipeline find the planted root causes?")
    st.caption("Each seed generates a fresh synthetic factory (same planted events, different noise). The three scenarios are "
               "investigated and scored against what was planted. This tests the pipeline on synthetic data; "
               "it is not a claim about a real plant.")
    mode = st.radio("Run size", ["Quick (5 seeds, 15 trials)", "Extended (25 seeds, 75 trials, about 1 minute)"], horizontal=True)
    if st.button("Run benchmark"):
        seeds = (42, 1, 2, 3, 4) if mode.startswith("Quick") else (42,) + tuple(range(1, 25))
        bar = st.progress(0.0, text="Starting...")
        st.session_state["bench"] = run_benchmark(seeds=seeds, progress=lambda p, msg: bar.progress(p, text=msg))
        bar.empty()
    res = st.session_state.get("bench") or load_saved_benchmark()
    if not res:
        st.info("No results yet. Click **Run benchmark**.")
    else:
        n = res["n"]
        full = sum(1 for t in res["trials"] if all(t[k] for k in ("detected", "root_cause_found", "red_herrings_rejected", "fix_verified", "capa_complete")))
        st.success(f"{full} of {n} scenario runs fully correct across {len(res['seeds'])} seeds.")
        metric_labels = {"detected": "Defect detected", "root_cause_found": "Root cause found", "red_herrings_rejected": "Red herrings rejected",
                  "fix_verified": "Fix verified", "capa_complete": "CAPA complete + approval-gated"}
        cols = st.columns(len(metric_labels))
        for col, (k, label) in zip(cols, metric_labels.items()):
            col.metric(label, f"{res['summary'][k]}/{n}")
        tbl = pd.DataFrame(res["trials"])
        for k in metric_labels:
            tbl[k] = tbl[k].map({True: "✅", False: "❌"})
        st.dataframe(tbl[["seed", "scenario", *metric_labels, "top_confidence"]].rename(columns={**metric_labels, "top_confidence": "Top confidence %"}),
                     hide_index=True)
        st.caption("Agents used: " + ("LLM + guardrails" if res.get("use_llm") else "deterministic statistics + rule-based agents") +
                   ". Misses are shown, not hidden.")

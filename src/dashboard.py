"""Dashboard view: KPI cards, confidence ring, baseline-vs-defect panels,
open-case table, audit log, plant-system routing and the pipeline stepper.

dashboard_html() returns ONE string of HTML+CSS (no blank lines, no indentation) so it can be
passed to st.markdown(..., unsafe_allow_html=True) without Markdown mangling it.
"""
import html
import re

import pandas as pd

NAMES = {
    "stencil_age_hrs": "Stencil age", "squeegee_pressure_kgf": "Squeegee pressure",
    "reflow_peak_temp_c": "Reflow peak temp", "reflow_zone4_temp_c": "Reflow zone-4 temp",
    "placement_offset_um": "Placement offset", "humidity_pct": "Humidity", "belt_speed_cm_min": "Belt speed",
    "batch_id": "Component batch", "supplier_id": "Supplier", "shift": "Shift", "operator_id": "Operator", "line": "Line",
}
UNITS = {
    "stencil_age_hrs": " h", "squeegee_pressure_kgf": " kgf", "reflow_peak_temp_c": " °C",
    "reflow_zone4_temp_c": " °C", "placement_offset_um": " µm", "humidity_pct": " %", "belt_speed_cm_min": " cm/min",
}
STEPS = ["Detect", "Investigate", "Hypothesize", "Plan", "Approve", "Execute", "Verify"]

CSS = """
.dt{font-family:Inter,'Segoe UI',system-ui,-apple-system,sans-serif;color:#1e1b4b;background:linear-gradient(160deg,#f6f3ff 0%,#e8e3ff 100%);border-radius:22px;padding:22px;box-shadow:0 10px 40px rgba(99,70,255,.14);line-height:1.35}
.dt *{box-sizing:border-box}
.dt-kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
.dt-kpi{background:linear-gradient(180deg,#fff,#f5f2ff);border:1px solid #e4defa;border-radius:12px;padding:12px 16px;display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:13px;color:#4b5563;box-shadow:0 2px 8px rgba(99,70,255,.06)}
.dt-kpi b{font-size:22px;color:#1e1b4b;font-weight:600;margin-left:6px}
.dt-kpi.red{background:linear-gradient(180deg,#fff,#fff0f0);border-color:#fad2d2}
.dt-up{color:#16a34a;font-size:12px;font-weight:600}.dt-down{color:#ef4444;font-size:12px;font-weight:600}
.dt-title{display:flex;align-items:center;gap:14px;margin:24px 0 16px;font-size:18px;color:#3b3a5a;font-weight:500;justify-content:center}
.dt-title:before,.dt-title:after{content:"";flex:1;height:1px;background:linear-gradient(90deg,transparent,#c9c1f3,transparent)}
.dt-main{display:grid;grid-template-columns:1fr 230px 1fr;gap:10px;align-items:center}
.dt-panel{background:#fff;border:1px solid #ebe8fb;border-radius:14px;padding:16px 18px;box-shadow:0 6px 22px rgba(99,70,255,.09)}
.dt-h{margin:0 0 10px;font-size:14.5px;font-weight:600;color:#1e1b4b;line-height:1.3}
.dt-h span{font-weight:400;color:#6b7280;font-size:12px;margin-left:6px}
.dt-row{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:9px 8px;border-bottom:1px solid #f1effc;font-size:13px;color:#374151}
.dt-row small{color:#8b8aa5;font-size:11px;display:block}
.dt-total{display:flex;justify-content:flex-end;align-items:center;gap:10px;margin-top:12px;padding-top:4px;font-size:13px;color:#4b5563}
.dt-total b{font-size:16px;color:#1e1b4b}
.dt-ringwrap{display:flex;flex-direction:column;align-items:center;position:relative;padding:6px 0}
.dt-ringwrap:before{content:"";position:absolute;left:-10px;right:-10px;top:104px;height:2px;background:linear-gradient(90deg,#c4b5fd,#8b5cf6,#c4b5fd);opacity:.55}
.dt-ring{position:relative;z-index:1;width:196px;height:196px;border-radius:50%;display:flex;align-items:center;justify-content:center;box-shadow:0 0 46px rgba(124,58,237,.5)}
.dt-disc{width:160px;height:160px;border-radius:50%;background:radial-gradient(circle at 50% 30%,#6a4cff,#221a5c 80%);color:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;box-shadow:inset 0 0 22px rgba(255,255,255,.18)}
.dt-disc b{font-size:42px;font-weight:600;line-height:1}
.dt-disc span{font-size:12.5px;opacity:.88;margin-top:6px;padding:0 14px}
.dt-ringcap{position:relative;z-index:1;margin-top:10px;font-size:12px;color:#5b5880;text-align:center;max-width:210px}
.dt-pill{display:inline-block;min-width:58px;text-align:center;padding:3px 11px;border-radius:6px;color:#fff;font-size:12px;font-weight:600;white-space:nowrap}
.dt-pill.red{background:#ef4444}.dt-pill.orange{background:#f59e0b}.dt-pill.green{background:#22c55e}.dt-pill.purple{background:#7c5cff}
.dt-bottom{display:grid;grid-template-columns:2fr 1fr;gap:16px;margin-top:18px}
.dt-col{display:flex;flex-direction:column;gap:16px}
.dt table,.dt th,.dt td,.dt tr{border:0;background:transparent;margin:0}
.dt-table{width:100%;border-collapse:collapse;font-size:13px;margin-top:4px}
.dt .dt-table th{text-align:left;font-weight:500;color:#6b7280;font-size:12px;padding:6px 8px;border-bottom:1px solid #eeeafb}
.dt .dt-table td{padding:10px 8px;border-bottom:1px solid #f4f2fd;color:#374151;vertical-align:middle}
.dt-log{list-style:none;margin:0;padding:0 0 0 4px;position:relative}
.dt-log li{display:flex;gap:10px;align-items:flex-start;font-size:12.5px;color:#374151;padding:6px 0;position:relative}
.dt-log li:not(:last-child):after{content:"";position:absolute;left:8px;top:26px;bottom:-6px;width:1px;background:#d9d3fb}
.dt-dot{flex:0 0 18px;height:18px;border-radius:50%;border:1.5px solid #8b5cf6;color:#6d4aff;font-size:10px;display:flex;align-items:center;justify-content:center;background:#fff;margin-top:1px}
.dt-chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:6px}
.dt-chip{border:1px solid #e0daf8;border-radius:8px;padding:6px 12px;font-size:12.5px;font-weight:600;color:#4338ca;background:#faf9ff}
.dt-chip i{display:inline-block;width:7px;height:7px;border-radius:50%;background:#22c55e;margin-right:6px}
.dt-steps{display:flex;align-items:flex-start;justify-content:space-between;padding:6px 2px 0;width:100%}
.dt-stepper{flex:1;display:flex;align-items:center}
.dt-step{display:flex;flex-direction:column;align-items:center;gap:6px;font-size:12px;color:#6b7280;min-width:58px}
.dt-step .c{width:40px;height:40px;border-radius:12px;border:1.5px solid #d6cffa;background:#fff;display:flex;align-items:center;justify-content:center;font-weight:600;color:#9a93c9}
.dt-step.done .c{border-color:#8b5cf6;color:#6d4aff}
.dt-step.on .c{background:linear-gradient(180deg,#8b6bff,#6d4aff);color:#fff;border-color:#6d4aff;box-shadow:0 6px 18px rgba(109,74,255,.45)}
.dt-step.on,.dt-step.done{color:#3b3a5a;font-weight:600}
.dt-conn{flex:1;height:2px;margin-top:19px;background:repeating-linear-gradient(90deg,#cfc7f7 0 5px,transparent 5px 9px)}
.dt-conn.done{background:#8b5cf6}
@media (max-width:900px){.dt-kpis{grid-template-columns:repeat(2,1fr)}.dt-main,.dt-bottom{grid-template-columns:1fr}.dt-ringwrap:before{display:none}.dt-step{min-width:0;font-size:10px}}
"""


def esc(x):
    return html.escape(str(x))


def describe(cond):
    """'stencil_age_hrs >= 31.500' -> ('Stencil age', '< 31.5 h', '≥ 31.5 h')."""
    m = re.match(r"\s*(\w+)\s*(>=|<=|==)\s*(.+?)\s*$", cond)
    if not m:
        return cond, "", cond
    col, op, val = m.groups()
    val = val.strip("'\"")
    label = NAMES.get(col, col.replace("_", " ").title())
    if op == "==":
        return label, "all others", val
    num = f"{round(float(val), 2):g}{UNITS.get(col, '')}"
    return label, (f"< {num}" if op == ">=" else f"> {num}"), (f"≥ {num}" if op == ">=" else f"≤ {num}")


def pct(x, digits=1):
    return f"{x * 100:.{digits}f}%"


def _arrow(cur, prev, good_when_up):
    if prev in (None, 0) or cur is None or cur == prev:
        return ""
    up = cur > prev
    good = up == good_when_up
    return f'<span class="{"dt-up" if good else "dt-down"}">{"↑" if up else "↓"}</span>'


# ------------------------------------------------------------------ sections
def _kpis(df, as_of, report, approvals, n_cases):
    day = pd.Timedelta(days=1)
    cur = df[(df["timestamp"] >= as_of - 7 * day) & (df["timestamp"] < as_of)]
    prev = df[(df["timestamp"] >= as_of - 14 * day) & (df["timestamp"] < as_of - 7 * day)]
    boards, d_cur = len(cur), int(cur["is_defect"].sum())
    d_prev = int(prev["is_defect"].sum()) if len(prev) else None
    fpy = 1 - cur["is_defect"].mean() if boards else None
    fpy_prev = 1 - prev["is_defect"].mean() if len(prev) else None

    if report:
        pending = sum(1 for a in report["capa"]["actions"] if approvals.get(a["ticket_id"], "PENDING_APPROVAL") == "PENDING_APPROVAL")
        last = ("Pending approval", pending)
    else:
        last = ("Open cases", n_cases)

    cards = [
        ("Boards inspected (7d)", f"{boards:,}", "", ""),
        ("First-pass yield", pct(fpy) if fpy is not None else "-", _arrow(fpy, fpy_prev, True), ""),
        ("Defects detected (7d)", f"{d_cur}", _arrow(d_cur, d_prev, False), "red"),
        (last[0], f"{last[1]}", "", ""),
    ]
    return '<div class="dt-kpis">' + "".join(
        f'<div class="dt-kpi {cls}"><span>{esc(label)}<b>{esc(val)}</b></span>{arrow}</div>'
        for label, val, arrow, cls in cards) + "</div>"


def _rows(label, sub, value_html):
    return f'<div class="dt-row"><span>{esc(label)}<small>{esc(sub)}</small></span>{value_html}</div>'


def _panels_and_ring(case, report):
    if report:
        top = report["hypotheses"]["hypotheses"][0] if report["hypotheses"]["hypotheses"] else None
    else:
        top = None

    if top:
        ev = top["evidence_table"][:3]
        left_rows, right_rows = "", ""
        for i, e in enumerate(ev):
            label, normal, bad = describe(e["condition"])
            left_rows += _rows(label, "healthy range", f'<b style="font-weight:500">{esc(normal)}</b>')
            colour = "red" if i == 0 else "orange"
            right_rows += _rows(label, f"defect rate {pct(e['rate_in_group'])}", f'<span class="dt-pill {colour}">{esc(bad)}</span>')
        base_rate, bad_rate = ev[0]["rate_elsewhere"], ev[0]["rate_in_group"]
        left = (f'<div class="dt-panel"><div class="dt-h">Healthy baseline<span>all other boards</span></div>{left_rows}'
                f'<div class="dt-total">Defect rate: <b>{pct(base_rate)}</b></div></div>')
        right = (f'<div class="dt-panel"><div class="dt-h">Defect cluster<span>{esc(case["case_id"])}</span></div>{right_rows}'
                 f'<div class="dt-total">Defect rate: <b>{pct(bad_rate)}</b></div></div>')
        conf, label, cap = top["confidence"], "Root-cause confidence", top["title"]
    else:
        left_rows = _rows("Defect-rate target", "acceptable limit", f'<b style="font-weight:500">{pct(case["target_rate"])}</b>')
        right_rows = "".join(
            _rows(f"Line {p['line']}", f"{p['defects']} defects / {p['boards']:,} boards (3d)", f'<span class="dt-pill red">{pct(p["rate"])}</span>')
            for p in case["per_line"])
        left = f'<div class="dt-panel"><div class="dt-h">Target<span>quality limit</span></div>{left_rows}</div>'
        right = f'<div class="dt-panel"><div class="dt-h">Observed<span>{esc(case["case_id"])}</span></div>{right_rows}</div>'
        conf, label, cap = None, "Awaiting investigation", "Run the investigation to rank root causes"

    p = f"{conf}%" if conf is not None else "0%"
    big = f"{conf}%" if conf is not None else "-"
    ring = (f'<div class="dt-ringwrap"><div class="dt-ring" style="background:conic-gradient(#a78bfa {p},rgba(167,139,250,.2) 0)">'
            f'<div class="dt-disc"><b>{esc(big)}</b><span>{esc(label)}</span></div></div>'
            f'<div class="dt-ringcap">{esc(cap)}</div></div>')
    return f'<div class="dt-main">{left}{ring}{right}</div>'


def _alerts(cases, report, approvals, verified, tables, as_of):
    rows = []
    for c in cases:
        is_reported = bool(report) and report["case"]["case_id"] == c["case_id"]
        if is_reported and verified:
            status = '<span class="dt-pill green">Resolved</span>'
        elif is_reported and any(v == "APPROVED" for v in approvals.values()):
            status = '<span class="dt-pill purple">Fix in progress</span>'
        elif is_reported and report["hypotheses"]["needs_human_review"]:
            status = '<span class="dt-pill orange">Review Needed</span>'
        elif is_reported:
            status = '<span class="dt-pill purple">AI Investigated</span>'
        else:
            status = '<span class="dt-pill red">AI Detected</span>'
        if is_reported and report["hypotheses"]["hypotheses"]:
            labels = [describe(f)[0] for f in report["hypotheses"]["hypotheses"][0]["supporting_factors"][:2]]
            issue = " + ".join(labels)
        else:
            issue = f"{pct(max(p['rate'] for p in c['per_line']))} vs {pct(c['target_rate'], 0)} target"
        rows.append((c["case_id"][-10:], c["defect_type"].replace("_", " ").title(), ", ".join(c["affected_lines"]), issue, status))

    log = tables["capa_log"]
    closed = log[log["date"] <= as_of].sort_values("date", ascending=False).head(2)
    for _, r in closed.iterrows():
        text = r["action"] if len(r["action"]) <= 34 else r["action"][:33] + "…"
        rows.append((r["capa_id"], "Corrective action", "All" if r["line"] == "ALL" else r["line"], text,
                     '<span class="dt-pill green">Resolved</span>'))

    body = "".join(f"<tr><td>{esc(a)}</td><td>{esc(b)}</td><td>{esc(c)}</td><td>{esc(d)}</td><td>{s}</td></tr>"
                   for a, b, c, d, s in rows)
    return ('<div class="dt-panel"><div class="dt-h">Defect case alerts</div><table class="dt-table"><tr><th>Case</th><th>Defect</th>'
            f'<th>Lines</th><th>Issue</th><th>Status</th></tr>{body}</table></div>')


def _trim(text, n=64):
    return text if len(text) <= n else text[: n - 1] + "…"


def _audit(case, report, approvals, as_of, n_cases):
    if report:
        items = [f"{t['agent']} agent: {_trim(t['result'].replace('_', ' ').replace('@', ' on '))}" for t in report["trace"]]
        items += [f"Engineer approved {tid}" for tid, s in approvals.items() if s == "APPROVED"]
    else:
        items = [f"Triage opened {n_cases} case(s) as of {as_of:%d %b}", "Awaiting investigation"]
    items = items[-5:]
    lis = "".join(f'<li><span class="dt-dot">✓</span><span>{esc(t)}</span></li>' for t in items)
    return f'<div class="dt-panel"><div class="dt-h">Agent audit log</div><ul class="dt-log">{lis}</ul></div>'


def _systems():
    chips = "".join(f'<span class="dt-chip"><i></i>{n}</span>' for n in ("MES", "CMMS", "QMS", "ERP / SCM"))
    return f'<div class="dt-panel"><div class="dt-h">Plant system routing</div><div class="dt-chips">{chips}</div></div>'


def _stepper(report, approvals, verified):
    if verified:
        done, active = set(range(7)), None
    elif report and any(v == "APPROVED" for v in approvals.values()):
        done, active = set(range(6)), 6
    elif report:
        done, active = set(range(4)), 4
    else:
        done, active = set(), 0
    out = []
    for i, name in enumerate(STEPS):
        cls = "on" if i == active else ("done" if i in done else "")
        mark = "✓" if i in done else str(i + 1)
        out.append(f'<div class="dt-step {cls}"><div class="c">{mark}</div>{name}</div>')
        if i < len(STEPS) - 1:
            out.append(f'<div class="dt-conn {"done" if i in done else ""}"></div>')
    return f'<div class="dt-panel dt-stepper"><div class="dt-steps">{"".join(out)}</div></div>'


# ------------------------------------------------------------------ public
def dashboard_html(df, tables, cases, case_idx, as_of, report=None, approvals=None, verified=False):
    approvals = approvals or {}
    case = cases[case_idx]
    left_col = f'<div class="dt-col">{_alerts(cases, report, approvals, verified, tables, as_of)}{_stepper(report, approvals, verified)}</div>'
    right_col = f'<div class="dt-col">{_audit(case, report, approvals, as_of, len(cases))}{_systems()}</div>'
    body = (_kpis(df, as_of, report, approvals, len(cases)) +
            '<div class="dt-title">AI Defect Investigation</div>' +
            _panels_and_ring(case, report) +
            f'<div class="dt-bottom">{left_col}{right_col}</div>')
    return f"<style>{CSS}</style><div class=\"dt\">{body}</div>".replace("\n", "")


def compute_verified(df, tables, report, approvals):
    """True if an approved fix exists and the before/after test says VERIFIED."""
    if not report or not any(v == "APPROVED" for v in approvals.values()):
        return False
    from src.orchestrator import find_logged_fix, run_verification
    fix = find_logged_fix(tables, report["case"])
    if fix is None:
        return False
    fd = pd.Timestamp(fix["date"])
    return run_verification(df, report["case"], fd, fd + pd.Timedelta(days=7), window_days=7)["verdict"] == "VERIFIED"

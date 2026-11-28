"""One-click 8D problem-solving report (Word .docx).

8D is the standard quality-engineering format. Everything numeric comes from the
investigation report, verification result and impact estimate; the document is clearly
marked as a machine-generated draft that engineers review and sign.
"""
import io

import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from src.dashboard import describe
from src.impact import money

INDIGO = RGBColor(0x3B, 0x2F, 0x8F)
GREY = RGBColor(0x6B, 0x72, 0x80)
HEAD_FILL, ALT_FILL = "3B2F8F", "F3F1FF"
STATUS = {"APPROVED": "Approved", "REJECTED": "Rejected"}


# ------------------------------------------------------------------ helpers
def _shade(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")      # CLEAR, never SOLID (SOLID renders black)
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def _cell_text(cell, text, bold=False, color=None, size=9.5):
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run(str(text))
    run.bold = bold
    run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color


def _fix_widths(table, widths):
    """Fixed layout with matching gridCol and cell widths (Word and LibreOffice both honour it)."""
    tbl_pr = table._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tbl_pr.append(layout)
    for i, w in enumerate(widths):
        table.columns[i].width = Inches(w)
        for row in table.rows:
            row.cells[i].width = Inches(w)
    for row in table.rows:                      # never split a row across pages
        cant = OxmlElement("w:cantSplit")
        row._tr.get_or_add_trPr().append(cant)


def _table(doc, headers, rows, widths):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for i, h in enumerate(headers):
        c = t.rows[0].cells[i]
        _cell_text(c, h, bold=True, color=RGBColor(255, 255, 255))
        _shade(c, HEAD_FILL)
    for r_i, row in enumerate(rows):
        cells = t.add_row().cells
        for i, val in enumerate(row):
            _cell_text(cells[i], val)
            if r_i % 2 == 1:
                _shade(cells[i], ALT_FILL)
    _fix_widths(t, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def _kv_table(doc, pairs, widths=(1.9, 4.5)):
    t = doc.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    t.autofit = False
    for k, v in pairs:
        cells = t.add_row().cells
        _cell_text(cells[0], k, bold=True)
        _shade(cells[0], ALT_FILL)
        _cell_text(cells[1], v)
    _fix_widths(t, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _heading(doc, text, level=1):
    h = doc.add_heading(text, level=level)
    for r in h.runs:
        r.font.color.rgb = INDIGO
        r.font.name = "Calibri"
    h.paragraph_format.keep_with_next = True
    return h


def _bullets(doc, items):
    for it in items:
        p = doc.add_paragraph(str(it), style="List Bullet")
        p.paragraph_format.space_after = Pt(2)


def _para(doc, text, italic=False, color=None, size=None):
    p = doc.add_paragraph()
    r = p.add_run(text)
    r.italic = italic
    if color is not None:
        r.font.color.rgb = color
    if size:
        r.font.size = Pt(size)
    p.paragraph_format.space_after = Pt(4)
    return p


def _add_page_number_footer(section, label):
    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(f"{label}  |  Page ")
    run.font.size = Pt(8.5)
    run.font.color.rgb = GREY
    for tag, text in (("begin", None), (None, "PAGE"), ("end", None)):
        r = p.add_run()
        r.font.size = Pt(8.5)
        r.font.color.rgb = GREY
        if tag:
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), tag)
            r._r.append(fc)
        else:
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = text
            r._r.append(it)


def _trend_chart(points, target, fix_date=None):
    """PNG bytes of the daily defect-rate chart, or None if matplotlib is unavailable."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:  # noqa: BLE001 - the report is still useful without the chart
        return None
    if not points:
        return None
    s = pd.DataFrame(points, columns=["date", "rate"])
    s["date"] = pd.to_datetime(s["date"])
    fig, ax = plt.subplots(figsize=(6.3, 2.5), dpi=170)
    ax.plot(s["date"], s["rate"] * 100, color="#6d4aff", marker="o", markersize=3, linewidth=1.6)
    ax.axhline(target * 100, color="#16a34a", linestyle=":", linewidth=1.2, label=f"Target {target:.0%}")
    if fix_date is not None:
        ax.axvline(pd.Timestamp(fix_date), color="#ef4444", linestyle="--", linewidth=1.2, label="Fix executed")
    ax.set_ylabel("Daily defect rate (%)", fontsize=8)
    ax.tick_params(labelsize=7.5)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(fontsize=7.5, frameon=False)
    fig.autofmt_xdate()
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


# ------------------------------------------------------------------ public
def build_8d_report(report, verification=None, fix=None, approvals=None, impact=None, learned=False):
    approvals = approvals or {}
    case, hyp, capa, pack = report["case"], report["hypotheses"], report["capa"], report["evidence_pack"]
    top = hyp["hypotheses"][0] if hyp["hypotheses"] else None
    as_of = pd.Timestamp(case["as_of"])
    verified = bool(verification) and verification.get("verdict") == "VERIFIED"
    status_text = ("Closed: fix verified" if verified else
                   "Fix executed: verification " + verification["verdict"].replace("_", " ").lower() if verification and "verdict" in verification else
                   "Open: actions awaiting approval")

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.27), Inches(11.69)   # A4
    sec.left_margin = sec.right_margin = Inches(0.9)
    sec.top_margin = sec.bottom_margin = Inches(0.8)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    _add_page_number_footer(sec, f"DefectTrace AI  |  8D report  |  {case['case_id']}")

    t = doc.add_paragraph()
    r = t.add_run("8D Problem-Solving Report")
    r.bold, r.font.size, r.font.color.rgb = True, Pt(24), INDIGO
    _para(doc, f"{case['defect_type'].replace('_', ' ').title()}  |  Lines {', '.join(case['affected_lines'])}  |  {as_of:%d %B %Y}",
          color=GREY, size=12)
    _para(doc, "Draft prepared automatically by DefectTrace AI from inspection and process data. "
               "Engineers must review the findings and sign off before closure.", italic=True, color=GREY, size=9.5)

    _kv_table(doc, [
        ("Case ID", case["case_id"]),
        ("Defect type", case["defect_type"].replace("_", " ").title()),
        ("Scope", case["scope_line"] or "Plant-wide (several lines affected)"),
        ("Detected as of", f"{as_of:%d %b %Y}"),
        ("Severity (excess defects, 3 days)", case["severity"]),
        ("Status", status_text),
    ])

    # D0 / D1
    _heading(doc, "D0  Trigger and emergency response")
    _para(doc, f"Triage opened this case because the defect rate exceeded {case['target_rate']:.0%} (target) by at least "
               f"{2:.0f}x over the last {case['window_days']} days.")
    _table(doc, ["Line", "Defects", "Boards", "Defect rate", "Target"],
           [[p["line"], p["defects"], f"{p['boards']:,}", f"{p['rate']:.1%}", f"{case['target_rate']:.0%}"] for p in case["per_line"]],
           [1.0, 1.2, 1.2, 1.5, 1.5])

    _heading(doc, "D1  Team")
    _table(doc, ["Role", "Function", "Name"],
           [["Team leader", "Quality", "__________________"], ["Member", "Production", "__________________"],
            ["Member", "Maintenance", "__________________"], ["Member", "Procurement", "__________________"]],
           [1.6, 2.2, 2.6])

    # D2
    _heading(doc, "D2  Problem description")
    worst = max(case["per_line"], key=lambda p: p["rate"])
    _bullets(doc, [
        f"What: {case['defect_type'].replace('_', ' ').lower()} flagged by automated optical inspection.",
        f"Where: {', '.join(case['affected_lines'])}.",
        f"When: window ending {as_of:%d %b %Y}; analysis look-back {pack['window']['start'][:10]} to {pack['window']['end'][:10]}.",
        f"How much: worst line {worst['line']} at {worst['rate']:.1%} ({worst['defects']} defects in {worst['boards']:,} boards) "
        f"against a {case['target_rate']:.0%} target.",
    ])
    points = verification["daily_rate"] if verification and verification.get("daily_rate") else pack["daily_rate_trend"]
    chart = _trend_chart(points, case["target_rate"], fix["date"] if fix else None)
    if chart:
        doc.add_picture(io.BytesIO(chart), width=Inches(6.2))
        doc.paragraphs[-1].paragraph_format.keep_with_next = True
        _para(doc, "Daily defect rate" + (" around the corrective action." if verification else " in the look-back window."),
              italic=True, color=GREY, size=9)

    def action_rows(kind):
        rows = []
        for a in capa["actions"]:
            if a["type"] == kind:
                rows.append([a["ticket_id"], a["description"], a["owner_team"], a["priority"],
                             STATUS.get(approvals.get(a["ticket_id"]), "Pending approval")])
        return rows or [["-", "No action of this type was planned.", "-", "-", "-"]]

    action_headers, action_widths = ["Ticket", "Action", "Owner", "Priority", "Status"], [0.75, 3.1, 0.95, 0.65, 0.95]

    _heading(doc, "D3  Interim containment actions")
    _table(doc, action_headers, action_rows("containment"), action_widths)

    # D4
    _heading(doc, "D4  Root-cause analysis")
    _para(doc, "Method: every candidate factor (shift, operator, batch, supplier and process parameters) was ranked by relative "
               "risk, then re-tested inside strata of other variables to separate real drivers from proxies.", size=10)
    if top:
        _para(doc, f"Most likely root cause ({top['confidence']}% confidence): {top['title']}").runs[0].bold = True
        _para(doc, top["root_cause"])
        if top["confidence_reasoning"]:
            _para(doc, top["confidence_reasoning"], italic=True, color=GREY, size=9.5)
        _table(doc, ["Evidence", "Boards", "Defect rate in group", "Elsewhere", "Rel. risk", "Robustness"],
               [[" ".join(describe(e["condition"])[0::2]), f"{e['boards']:,}", f"{e['rate_in_group']:.1%}",
                 f"{e['rate_elsewhere']:.1%}", (f"{e['relative_risk']:.1f}x" if e["relative_risk"] <= 50 else ">50x"),
                 e["robustness"].replace("likely_", "").replace("_", " ")] for e in top["evidence_table"]],
               [1.9, 0.7, 1.2, 0.9, 0.8, 0.9])
        _para(doc, f"Validate on the line: {top['validation_step']}")
        if len(hyp["hypotheses"]) > 1:
            _para(doc, "Other hypotheses considered:").runs[0].bold = True
            _bullets(doc, [f"{h['title']} ({h['confidence']}%)" for h in hyp["hypotheses"][1:]])
    else:
        _para(doc, "No hypothesis reached the evidence threshold; escalate to a quality engineer.")
    if hyp["ruled_out"]:
        _para(doc, "Ruled out as non-causal:").runs[0].bold = True
        _bullets(doc, [f"{' '.join(describe(r['factor'])[0::2])}: {r['reason']}" for r in hyp["ruled_out"]])
    if report["similar_past_cases"]:
        _para(doc, "Similar past cases:").runs[0].bold = True
        _bullets(doc, [f"{c['case_id']} ({c['date']}): {c['root_cause']}. Outcome: {c['outcome']}" for c in report["similar_past_cases"]])
    if hyp["needs_human_review"]:
        _para(doc, "Note: the evidence is not conclusive enough to act automatically; engineer review is required.",
              italic=True, color=RGBColor(0xB4, 0x53, 0x09))

    # D5
    _heading(doc, "D5  Permanent corrective actions")
    _table(doc, action_headers, action_rows("corrective"), action_widths)

    # D6
    _heading(doc, "D6  Implementation and verification")
    if verification and "before" in verification:
        v = verification
        _table(doc, ["Period", "Defects", "Boards", "Defect rate"],
               [["Before the fix", v["before"]["defects"], f"{v['before']['boards']:,}", f"{v['before']['rate']:.2%}"],
                ["After the fix", v["after"]["defects"], f"{v['after']['boards']:,}", f"{v['after']['rate']:.2%}"]],
               [2.0, 1.4, 1.4, 1.6])
        _para(doc, f"Verdict: {v['verdict'].replace('_', ' ')}. {v['detail']} Reduction {v['reduction']:.0%} "
                   f"(p = {v['p_value']}); target {v['target_rate']:.0%} {'met' if v['target_met'] else 'not met'}.").runs[0].bold = True
        if v.get("control"):
            c = v["control"]
            _para(doc, f"Control lines {', '.join(c['lines'])}: {c['rate_before']:.2%} before, {c['rate_after']:.2%} after.")
        else:
            _para(doc, "The problem was plant-wide, so no unaffected line was available as a control.")
        if fix:
            _para(doc, f"Executed fix {fix['capa_id']} on {pd.Timestamp(fix['date']):%d %b %Y}: {fix['action']}.")
    else:
        sm = capa.get("success_metric")
        _para(doc, "Verification pending. "
              + (f"Success metric: {sm['defect_type'].replace('_', ' ').lower()} at or below {sm['target_rate']:.0%} "
                 f"within {sm['check_after_days']} days of the fix." if sm else ""))

    # D7
    _heading(doc, "D7  Preventive actions")
    _table(doc, action_headers, action_rows("preventive"), action_widths)
    if learned:
        _para(doc, "This verified case was saved to the case memory, so similar defects will retrieve it automatically.",
              italic=True, color=GREY, size=9.5)

    # D8
    _heading(doc, "D8  Closure and impact")
    if impact:
        a = impact["assumptions"]
        cur = a["currency"]
        rows = [["Cost of the problem in the look-back window", f"{money(impact['window_cost'], cur)} ({impact['window_excess_defects']} excess defects)"],
                ["Investigation time saved (vs manual)", f"{impact['investigation']['hours_saved']} h (about {money(impact['investigation']['value_saved'], cur)})"]]
        if impact["savings"]:
            s = impact["savings"]
            rows += [["Defects prevented per month", f"{s['defects_prevented_per_month']:.0f}"],
                     ["Estimated monthly saving", money(s["monthly_saving"], cur)],
                     ["Estimated annual saving", money(s["annual_saving"], cur)]]
        _kv_table(doc, rows, widths=(3.1, 3.3))
        _para(doc, f"Assumptions (editable, not plant data): rework {cur}{a['rework_cost']:,.0f} per defect, "
                   f"{a['scrap_fraction']:.0%} scrapped at {cur}{a['board_cost']:,.0f}, manual investigation {a['manual_hours']} h "
                   f"at {cur}{a['engineer_rate']:,.0f}/h.", italic=True, color=GREY, size=9)
    _table(doc, ["Sign-off", "Name", "Signature", "Date"],
           [["Quality lead", "", "", ""], ["Production manager", "", "", ""], ["Maintenance lead", "", "", ""]],
           [1.8, 1.8, 1.6, 1.2])

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()

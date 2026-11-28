"""Visual theme: global CSS plus small HTML components (hero, brand, timeline, confidence breakdown).

All HTML is built as compact single-line strings so st.markdown(..., unsafe_allow_html=True)
cannot mangle it. Text is escaped.
"""
import html

import streamlit as st

CSS = """
html,body,[class*="css"]{font-family:Inter,'Segoe UI',system-ui,-apple-system,sans-serif}
.block-container{padding-top:1.2rem;padding-bottom:3rem;max-width:1320px}
footer{display:none !important}
[data-testid="stExpandSidebarButton"],[data-testid="stSidebarCollapsedControl"]{background:linear-gradient(180deg,#8b6bff,#6d4aff);border-radius:12px;box-shadow:0 6px 18px rgba(109,74,255,.45)}
[data-testid="stExpandSidebarButton"] *,[data-testid="stSidebarCollapsedControl"] *{color:#fff !important;fill:#fff !important}
/* keep the sidebar open on desktop screens (delete the next 3 lines to allow collapsing it) */
@media (min-width:992px){[data-testid="stSidebarCollapseButton"],[data-testid="stSidebarCollapseButton"] button{display:none !important}}
h1,h2,h3,h4,h5{color:#1e1b4b;letter-spacing:-.01em}
[data-testid="stSidebar"]{border-right:1px solid #ebe8fb}
[data-testid="stSidebar"] .block-container{padding-top:1rem}
.hero{display:flex;justify-content:space-between;align-items:center;gap:18px;flex-wrap:wrap;background:linear-gradient(120deg,#4c1fff 0%,#7c5cff 55%,#a78bfa 100%);color:#fff;border-radius:20px;padding:22px 28px;margin-bottom:18px;box-shadow:0 14px 40px rgba(99,70,255,.28)}
.hero-title{font-size:26px;font-weight:700;letter-spacing:-.02em}
.hero-sub{font-size:14px;opacity:.88;margin-top:2px}
.hero-chips{display:flex;gap:8px;flex-wrap:wrap}
.hero-chips span{background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.28);border-radius:999px;padding:5px 13px;font-size:12.5px;backdrop-filter:blur(4px)}
.hero-chips span.eng{background:rgba(255,255,255,.95);color:#4c1fff;font-weight:600;border-color:transparent}
.brand{display:flex;align-items:center;gap:12px;margin:2px 0 14px}
.brand .logo{width:40px;height:40px;border-radius:12px;background:linear-gradient(135deg,#7c5cff,#4c1fff);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:20px;box-shadow:0 6px 16px rgba(109,74,255,.4)}
.brand b{display:block;font-size:17px;color:#1e1b4b;line-height:1.1}
.brand small{color:#6b7280;font-size:12px}
.stTabs [data-baseweb="tab-list"]{gap:4px;background:#ebe8ff;padding:5px;border-radius:14px;flex-wrap:wrap}
.stTabs [data-baseweb="tab"]{border-radius:10px;padding:8px 16px;height:auto;color:#4b4a7a;font-weight:500;background:transparent}
.stTabs [aria-selected="true"]{background:#fff !important;color:#4c1fff !important;box-shadow:0 2px 10px rgba(99,70,255,.18)}
.stTabs [data-baseweb="tab-highlight"],.stTabs [data-baseweb="tab-border"]{display:none}
[data-testid="stMetric"]{background:#fff;border:1px solid #e8e4fb;border-radius:14px;padding:14px 16px;box-shadow:0 4px 16px rgba(99,70,255,.07)}
[data-testid="stMetricLabel"]{color:#6b7280}
[data-testid="stMetricValue"]{color:#1e1b4b;font-weight:600}
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) {border-radius:16px}
div[data-testid="stVerticalBlockBorderWrapper"] > div[style*="border"]{border-radius:16px}
.stButton>button,.stDownloadButton>button{border-radius:10px;border:1px solid #d9d3fb;font-weight:500;transition:all .15s}
.stButton>button:hover,.stDownloadButton>button:hover{border-color:#7c5cff;color:#4c1fff;box-shadow:0 4px 14px rgba(109,74,255,.18)}
.stButton>button[kind="primary"]{background:linear-gradient(180deg,#8b6bff,#6d4aff);border:none;color:#fff;box-shadow:0 6px 18px rgba(109,74,255,.38)}
.stButton>button[kind="primary"]:hover{color:#fff;filter:brightness(1.06)}
[data-testid="stAlert"]{border-radius:14px}
[data-testid="stDataFrame"]{border:1px solid #e8e4fb;border-radius:12px;overflow:hidden}
[data-testid="stExpander"]{border-radius:14px;border:1px solid #e8e4fb;background:#fff}
.tl{position:relative;margin:4px 0 8px}
.tl-item{display:flex;align-items:flex-start;gap:12px;padding:8px 0;position:relative}
.tl-item:not(:last-child):after{content:"";position:absolute;left:13px;top:34px;bottom:-8px;width:2px;background:#ddd6fe}
.tl-dot{flex:0 0 28px;height:28px;border-radius:50%;background:linear-gradient(180deg,#8b6bff,#6d4aff);color:#fff;font-size:12px;font-weight:600;display:flex;align-items:center;justify-content:center;box-shadow:0 4px 10px rgba(109,74,255,.35)}
.tl-body{flex:1;font-size:13.5px;color:#374151}
.tl-body b{color:#1e1b4b;margin-right:6px}
.tl-sec{font-size:11.5px;color:#6d4aff;background:#f1edff;border-radius:999px;padding:2px 9px;white-space:nowrap}
.cf{background:linear-gradient(180deg,#faf9ff,#f4f1ff);border:1px solid #e8e4fb;border-radius:14px;padding:14px 16px;margin:6px 0 12px}
.cf-head{display:flex;align-items:center;gap:14px;margin-bottom:12px}
.cf-ring{flex:0 0 74px;width:74px;height:74px;border-radius:50%;display:flex;align-items:center;justify-content:center}
.cf-ring span{width:58px;height:58px;border-radius:50%;background:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:21px}
.cf-title{font-weight:600;color:#1e1b4b;font-size:15px}
.cf-level{display:inline-block;margin-left:8px;font-size:11.5px;font-weight:600;border-radius:999px;padding:2px 9px;color:#fff}
.cf-sub{font-size:12px;color:#6b7280;margin-top:3px}
.cf-note{font-size:12px;color:#b45309;margin-top:3px;font-weight:500}
.cf-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px 16px}
.cf-item{background:#fff;border:1px solid #ece9fb;border-radius:10px;padding:8px 11px}
.cf-top{display:flex;justify-content:space-between;font-size:12.5px;color:#374151}
.cf-top b{color:#1e1b4b}
.cf-bar{height:6px;border-radius:99px;background:#ece9fb;margin:6px 0 5px;overflow:hidden}
.cf-bar i{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#a78bfa,#6d4aff)}
.cf-item small{font-size:11px;color:#8b8aa5;line-height:1.3;display:block}
.pl{display:inline-block;border-radius:6px;padding:2px 9px;font-size:11.5px;font-weight:600;margin-right:5px;color:#fff}
.pl-p1{background:#ef4444}.pl-p2{background:#f59e0b}.pl-p3{background:#3b82f6}
.pl-containment{background:#fb7185}.pl-corrective{background:#7c5cff}.pl-preventive{background:#14b8a6}
.tk{font-weight:700;color:#1e1b4b;font-size:14px;margin-bottom:4px}
@media (max-width:900px){.cf-grid{grid-template-columns:1fr}.hero{padding:18px}}
"""


def esc(x):
    return html.escape(str(x))


def inject_css():
    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)


def brand_html():
    return ('<div class="brand"><div class="logo">D</div><div><b>DefectTrace AI</b>'
            '<small>Agentic quality platform</small></div></div>')


def hero_html(as_of, case, engine):
    chips = [f"As of {as_of:%d %b %Y}"]
    if case:
        chips.append(f"Case #{case['priority']} {case['defect_type'].replace('_', ' ').title()}")
    chips = "".join(f"<span>{esc(c)}</span>" for c in chips) + f'<span class="eng">Engine: {esc(engine)}</span>'
    return ('<div class="hero"><div><div class="hero-title">Manufacturing defect investigation</div>'
            '<div class="hero-sub">Evidence-backed root causes, approved actions and verified fixes</div></div>'
            f'<div class="hero-chips">{chips}</div></div>')


def timeline_html(trace):
    items = "".join(
        f'<div class="tl-item"><span class="tl-dot">{i}</span><div class="tl-body"><b>{esc(t["agent"])}</b>{esc(t["result"].replace("_", " ").replace("@", " on "))}</div>'
        f'<span class="tl-sec">{t["seconds"]:.1f}s</span></div>' for i, t in enumerate(trace, 1))
    return f'<div class="tl">{items}</div>'


def pill(text, kind):
    return f'<span class="pl pl-{esc(kind)}">{esc(text)}</span>'


def confidence_html(h):
    conf = int(h["confidence"])
    colour, level = (("#16a34a", "High") if conf >= 80 else ("#d97706", "Medium") if conf >= 60 else ("#dc2626", "Low"))
    note = ""
    ev = h.get("confidence_evidence")
    if h.get("confidence_llm") is not None and ev is not None and conf < ev:
        note = f'<div class="cf-note">The LLM lowered the score from {ev} to {conf} because it distrusts part of the evidence.</div>'
    grid = ""
    for c in h.get("confidence_breakdown", []):
        pct = 0 if not c["max"] else min(100, 100 * c["points"] / c["max"])
        grid += (f'<div class="cf-item"><div class="cf-top"><span>{esc(c["name"])}</span><b>{c["points"]:.0f}/{c["max"]}</b></div>'
                 f'<div class="cf-bar"><i style="width:{pct:.0f}%"></i></div><small>{esc(c["note"])}</small></div>')
    return (f'<div class="cf"><div class="cf-head"><div class="cf-ring" style="background:conic-gradient({colour} {conf}%,#e9e5ff 0)">'
            f'<span style="color:{colour}">{conf}</span></div><div><div class="cf-title">Evidence-based confidence'
            f'<span class="cf-level" style="background:{colour}">{level}</span></div>'
            '<div class="cf-sub">Computed from the statistics below. The LLM can lower the score but never raise it.</div>'
            f'{note}</div></div><div class="cf-grid">{grid}</div></div>')

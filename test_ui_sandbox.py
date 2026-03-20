"""
test_ui_sandbox.py — ROI Dashboard Design Sandbox v4
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Inline render_roi_dashboard() — no external files modified.
Charts removed. Fixed CSS injection bug (all style= attrs are
single-line strings). Cumulative all-time stats mocked.

Run:
    streamlit run test_ui_sandbox.py
"""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="ROI Dashboard · Sandbox v4",
    page_icon="◈",
    layout="centered",
    initial_sidebar_state="expanded",
)

ROOT           = Path(__file__).resolve().parent
MOCK_DATA_PATH = ROOT / "mock_data.json"

# ── Benchmark constants ───────────────────────────────────────────────────────
_HUMAN_SECS_PER_CO = 3_600   # 1 hr per company
_HUMAN_RATE_USD    = 57.69   # $120k/yr ÷ 2,080 hrs

# ── Design tokens ─────────────────────────────────────────────────────────────
_BG_CARD = "#0a0e18"
_BG_HEAD = "#060a12"
_BORDER  = "#1a2535"
_AMBER   = "#e8a020"
_CYAN    = "#00c8e0"
_TEXT1   = "#c8d4e0"
_TEXT3   = "#3a5068"

# ── Global CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@300;400;500;600&family=IBM+Plex+Sans+Condensed:wght@400;500;600;700&display=swap');
#MainMenu, header, footer { visibility: hidden; }
.stApp { background: #070b10; }
html, body, [class*="css"] { font-family: 'IBM Plex Mono', 'Courier New', monospace; color: #c8d4e0; }
section[data-testid="stSidebar"] { background: #0a0e18 !important; border-right: 1px solid #1a2535 !important; }
section[data-testid="stSidebar"] label, section[data-testid="stSidebar"] p { color: #6b8099 !important; font-size: 0.78rem !important; }
.stSlider [data-baseweb="slider"] [role="slider"] { background-color: #00c8e0 !important; border-color: #00c8e0 !important; }
div[data-testid="stButton"] > button[kind="primary"] { background: linear-gradient(130deg,#00c8e0,#0090a8) !important; border: none !important; border-radius: 0 !important; color: #060d10 !important; font-weight: 700 !important; letter-spacing: 0.1em !important; text-transform: uppercase !important; font-size: 0.75rem !important; font-family: 'IBM Plex Mono', monospace !important; }
hr { border: none !important; border-top: 1px solid #1a2535 !important; margin: 1.2rem 0 !important; }
div[data-testid="stAlert"][data-type="success"] { background: rgba(0,200,224,0.06) !important; border: 1px solid rgba(0,200,224,0.2) !important; border-radius: 0 !important; }
div[data-testid="stAlert"][data-type="warning"] { background: rgba(232,160,32,0.06) !important; border: 1px solid rgba(232,160,32,0.22) !important; border-radius: 0 !important; }
div[data-testid="stAlert"][data-type="error"] { background: rgba(239,68,68,0.07) !important; border: 1px solid rgba(239,68,68,0.3) !important; border-radius: 0 !important; }
</style>
""", unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
#  HTML PRIMITIVES — all style= attributes are single-line (no newlines)
# ─────────────────────────────────────────────────────────────────────────────

def _section_label(text: str, border_color: str = _TEXT3) -> str:
    """Thin section divider with uppercase label."""
    return (
        f'<div style="display:flex;align-items:center;gap:0.7rem;'
        f'padding:0.55rem 0 0.45rem;">'
        f'<span style="font-family:\'IBM Plex Mono\',monospace;font-size:0.46rem;'
        f'font-weight:600;letter-spacing:0.22em;text-transform:uppercase;'
        f'color:{_TEXT3};white-space:nowrap;">{text}</span>'
        f'<span style="flex:1;height:1px;background:{_BORDER};display:block;"></span>'
        f'</div>'
    )


def _kpi(
    col,
    label: str,
    value: str,
    sub: str,
    value_color: str = _TEXT1,
    value_size: str = "2rem",
    accent: str = "",
) -> None:
    """
    Single KPI card rendered inside a Streamlit column.
    All CSS is on one line — no multiline style= attributes.
    accent: optional left-border color (empty = standard border).
    """
    left_border = f"border-left:2px solid {accent};" if accent else ""
    # Build each child element as a separate string — no nested f-string with newlines
    label_html = (
        f'<div style="font-family:\'IBM Plex Mono\',monospace;font-size:0.44rem;'
        f'font-weight:600;letter-spacing:0.18em;text-transform:uppercase;'
        f'color:{_TEXT3};margin-bottom:0.65rem;">'
        f'{label}</div>'
    )
    value_html = (
        f'<div style="font-family:\'IBM Plex Mono\',monospace;font-size:{value_size};'
        f'font-weight:500;letter-spacing:-0.04em;color:{value_color};'
        f'line-height:1;margin-bottom:0.5rem;">'
        f'{value}</div>'
    )
    sub_html = (
        f'<div style="font-family:\'IBM Plex Mono\',monospace;font-size:0.44rem;'
        f'color:{_TEXT3};letter-spacing:0.02em;line-height:1.45;">'
        f'{sub}</div>'
    )
    wrapper = (
        f'<div style="background:{_BG_CARD};border:1px solid {_BORDER};'
        f'{left_border}padding:1.1rem 1rem 1rem;">'
        f'{label_html}{value_html}{sub_html}'
        f'</div>'
    )
    col.markdown(wrapper, unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
#  render_roi_dashboard — v4 (charts removed, cumulative stats added)
# ─────────────────────────────────────────────────────────────────────────────

def render_roi_dashboard(
    num_companies: int,
    ai_execution_time_seconds: float,
    cumulative_companies: int = 450,
    cumulative_hours_saved: int = 450,
) -> None:
    """
    Executive-glance dashboard: no charts, two rows of KPI cards.

    Row 1 — THIS BATCH     : 3 cards (targets / execution / hours condensed)
    Row 2 — ALL-TIME       : 2 cards (total targets / total hours)
    Row 3 — Operational memo
    """
    if num_companies <= 0:
        return

    # ── Calculations ──────────────────────────────────────────────────────────
    ai_secs         = max(ai_execution_time_seconds, 0.1)
    ai_secs_per_co  = ai_secs / num_companies
    human_hrs_total = (num_companies * _HUMAN_SECS_PER_CO) / 3_600

    if ai_secs < 60:
        ai_time_label = f"{ai_secs:.1f}s"
    elif ai_secs < 3_600:
        ai_time_label = f"{ai_secs / 60:.1f} min"
    else:
        ai_time_label = f"{ai_secs / 3_600:.1f}h"

    human_hrs_label  = f"{human_hrs_total:.0f}h"
    cumul_weeks      = cumulative_hours_saved / 40  # standard 40hr work week
    cumul_weeks_str  = f"~{cumul_weeks:.0f} weeks"

    # ── Header bar ────────────────────────────────────────────────────────────
    header_left = (
        f'<div style="display:flex;align-items:center;gap:0.85rem;">'
        f'<span style="font-family:\'IBM Plex Mono\',monospace;font-size:0.5rem;'
        f'font-weight:600;letter-spacing:0.2em;text-transform:uppercase;color:{_AMBER};">'
        f'DEAL CATCHER AI</span>'
        f'<span style="font-family:\'IBM Plex Sans Condensed\',sans-serif;font-size:0.72rem;'
        f'font-weight:700;letter-spacing:0.1em;text-transform:uppercase;color:{_TEXT1};">'
        f'Coverage Leverage</span>'
        f'</div>'
    )
    header_right = (
        f'<div style="font-family:\'IBM Plex Mono\',monospace;font-size:0.44rem;'
        f'color:{_TEXT3};text-align:right;line-height:1.65;">'
        f'$120k/yr benchmark · 1hr/co. first-pass<br>'
        f'{num_companies} companies · {ai_time_label} pipeline'
        f'</div>'
    )
    st.markdown(
        f'<div style="display:flex;align-items:center;justify-content:space-between;'
        f'padding:0.55rem 1rem;background:{_BG_HEAD};border:1px solid {_BORDER};'
        f'border-bottom:1px solid #243347;margin-bottom:0;">'
        f'{header_left}{header_right}</div>',
        unsafe_allow_html=True,
    )

    # ════════════════════════════════════════════════════════════════════
    #  ROW 1 — THIS BATCH
    # ════════════════════════════════════════════════════════════════════
    st.markdown(_section_label("THIS BATCH"), unsafe_allow_html=True)

    b1, b2, b3 = st.columns(3, gap="small")
    _kpi(b1, "Targets Screened",      str(num_companies),   "this run",                   _TEXT1, "2.2rem")
    _kpi(b2, "Pipeline Execution",    ai_time_label,        f"{ai_secs_per_co:.1f}s per company", _CYAN, "2.2rem", _CYAN)
    _kpi(b3, "Analyst Hours Condensed", human_hrs_label,    "manual screening displaced", _AMBER, "2.2rem", _AMBER)

    # ════════════════════════════════════════════════════════════════════
    #  ROW 2 — ALL-TIME LEVERAGE
    # ════════════════════════════════════════════════════════════════════
    st.markdown(
        f'<div style="height:1px;background:{_BORDER};margin:1px 0;"></div>',
        unsafe_allow_html=True,
    )
    st.markdown(_section_label("ALL-TIME LEVERAGE · INFRASTRUCTURE ROI"), unsafe_allow_html=True)

    a1, a2 = st.columns(2, gap="small")
    _kpi(
        a1,
        "Total Targets Screened",
        f"{cumulative_companies:,}",
        "all scans to date",
        _TEXT1,
        "3rem",
    )
    _kpi(
        a2,
        "Total Analyst Hours Condensed",
        f"{cumulative_hours_saved:,}h",
        f"{cumul_weeks_str} of human labor · $120k/yr benchmark",
        _AMBER,
        "3rem",
        _AMBER,
    )

    # ════════════════════════════════════════════════════════════════════
    #  ROW 3 — Operational memo
    # ════════════════════════════════════════════════════════════════════
    memo_body = (
        f'<strong style="color:{_AMBER};">{human_hrs_label} of manual financial screening</strong> '
        f'condensed into a <strong style="color:{_CYAN};">{ai_time_label} pipeline</strong>. '
        f'By shifting from variable human labor ($120k/yr benchmark) to a fixed-infrastructure '
        f'AI pipeline, deal flow capacity scales without marginal headcount expansion. '
        f'To date, this agent has condensed '
        f'<strong style="color:{_AMBER};">{cumulative_hours_saved}h</strong> of first-pass review.'
    )
    tag_html = (
        f'<div style="font-family:\'IBM Plex Mono\',monospace;font-size:0.44rem;'
        f'font-weight:600;letter-spacing:0.2em;text-transform:uppercase;color:{_TEXT3};'
        f'margin-bottom:0.65rem;display:flex;align-items:center;gap:0.6rem;">'
        f'Operational Assessment'
        f'<span style="flex:1;height:1px;background:{_BORDER};display:block;"></span>'
        f'</div>'
    )
    body_html = (
        f'<p style="font-family:\'IBM Plex Sans Condensed\',sans-serif;font-size:0.88rem;'
        f'font-weight:400;color:#6b8099;line-height:1.85;margin:0;letter-spacing:0.01em;">'
        f'{memo_body}</p>'
    )
    st.markdown(
        f'<div style="background:{_BG_CARD};border:1px solid {_BORDER};'
        f'border-left:2px solid {_CYAN};padding:1.1rem 1.4rem 1rem;margin-top:1px;">'
        f'{tag_html}{body_html}</div>',
        unsafe_allow_html=True,
    )


# ─────────────────────────────────────────────────────────────────────────────
#  SIDEBAR
# ─────────────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown(
        '<div style="font-family:\'IBM Plex Mono\',monospace;font-size:0.52rem;'
        'font-weight:600;letter-spacing:0.18em;text-transform:uppercase;color:#00c8e0;'
        'margin-bottom:0.3rem;">◈ Sandbox v4</div>'
        '<div style="font-size:0.68rem;color:#3a5068;margin-bottom:1.4rem;line-height:1.5;">'
        'Inline dashboard · no source files modified.</div>',
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div style="font-size:0.58rem;letter-spacing:0.12em;text-transform:uppercase;'
        'color:#3a5068;font-weight:600;margin-bottom:0.5rem;">Data Source</div>',
        unsafe_allow_html=True,
    )

    num_companies: int = 0
    mock_load_error: str = ""

    if not MOCK_DATA_PATH.exists():
        mock_load_error = f"mock_data.json not found:\n{MOCK_DATA_PATH}"
    else:
        try:
            raw     = MOCK_DATA_PATH.read_text(encoding="utf-8")
            payload = json.loads(raw)
            if not isinstance(payload, list):
                mock_load_error = f"Expected JSON array, got {type(payload).__name__}"
            else:
                num_companies = len(payload)
        except json.JSONDecodeError as exc:
            mock_load_error = f"JSON parse error:\n{exc}"
        except OSError as exc:
            mock_load_error = f"File read error:\n{exc}"

    if mock_load_error:
        st.warning(f"⚠ mock_data.json\n\n{mock_load_error}")
        num_companies = st.number_input(
            "Manual override — num_companies",
            min_value=1, max_value=500, value=10, step=1,
        )
    else:
        st.success(f"✓ mock_data.json · {num_companies} companies")

    st.divider()

    st.markdown(
        '<div style="font-size:0.58rem;letter-spacing:0.12em;text-transform:uppercase;'
        'color:#3a5068;font-weight:600;margin-bottom:0.5rem;">Pipeline Simulation</div>',
        unsafe_allow_html=True,
    )

    ai_execution_time_seconds: float = st.slider(
        "ai_execution_time_seconds",
        min_value=1, max_value=120, value=15, step=1,
        help="Simulates wall-clock pipeline time. Typical range: 5–90s.",
    )

    # Live preview
    _co_prev = num_companies if num_companies > 0 else 1
    _hrs_prev = (_co_prev * _HUMAN_SECS_PER_CO) / 3_600
    st.markdown(
        f'<div style="margin-top:0.6rem;padding:0.65rem 0.85rem;background:#060a12;'
        f'border:1px solid #1a2535;border-left:2px solid #00c8e0;">'
        f'<div style="font-size:0.44rem;letter-spacing:0.14em;text-transform:uppercase;'
        f'color:#3a5068;margin-bottom:0.25rem;">Live preview</div>'
        f'<div style="font-family:\'IBM Plex Mono\',monospace;font-size:0.9rem;'
        f'color:#e8a020;letter-spacing:-0.02em;">{_hrs_prev:.0f}h → {ai_execution_time_seconds}s</div>'
        f'<div style="font-size:0.44rem;color:#3a5068;margin-top:0.2rem;">'
        f'analyst hours condensed this batch</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    st.divider()

    st.markdown(
        '<div style="font-size:0.58rem;letter-spacing:0.12em;text-transform:uppercase;'
        'color:#3a5068;font-weight:600;margin-bottom:0.5rem;">Cumulative (Mocked)</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div style="font-family:\'IBM Plex Mono\',monospace;font-size:0.62rem;'
        'color:#6b8099;line-height:1.8;">'
        'cumulative_companies = 450<br>'
        'cumulative_hours_saved = 450</div>',
        unsafe_allow_html=True,
    )

    st.divider()
    simulate = st.button("Simulate Render", type="primary", use_container_width=True)


# ─────────────────────────────────────────────────────────────────────────────
#  MAIN VIEW
# ─────────────────────────────────────────────────────────────────────────────
st.markdown(
    '<div style="margin-bottom:1.4rem;">'
    '<div style="font-size:0.5rem;font-weight:600;letter-spacing:0.18em;'
    'text-transform:uppercase;color:#e8a020;margin-bottom:0.35rem;">'
    'READ-ONLY SANDBOX · DEAL CATCHER AI AGENT</div>'
    '<div style="font-family:\'IBM Plex Mono\',monospace;font-size:1.35rem;'
    'font-weight:500;color:#c8d4e0;letter-spacing:-0.03em;line-height:1.1;">'
    'ROI Dashboard — v4</div>'
    '<div style="font-size:0.65rem;color:#3a5068;margin-top:0.35rem;">'
    'Inline dashboard · adjust slider · click Simulate Render</div>'
    '</div>',
    unsafe_allow_html=True,
)

if num_companies <= 0:
    st.warning("num_companies is 0 — check mock_data.json or use the manual override.")
    st.stop()

if simulate or "sandbox_v4_first_run" not in st.session_state:
    st.session_state["sandbox_v4_first_run"] = True
    st.divider()
    try:
        render_roi_dashboard(
            num_companies=num_companies,
            ai_execution_time_seconds=float(ai_execution_time_seconds),
            cumulative_companies=450,
            cumulative_hours_saved=450,
        )
    except Exception:
        import traceback
        tb = traceback.format_exc()
        st.error("render_roi_dashboard() raised an exception.\n\n" + tb)
        with st.expander("Raw traceback (copy-friendly)", expanded=True):
            st.code(tb, language="python")
else:
    st.markdown(
        '<div style="text-align:center;padding:3rem 0;color:#3a5068;'
        'font-size:0.72rem;letter-spacing:0.06em;">'
        '← Adjust controls and click <strong>Simulate Render</strong></div>',
        unsafe_allow_html=True,
    )

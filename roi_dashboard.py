"""
roi_dashboard.py — Institutional Coverage Leverage  v4
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
No-BS executive-glance dashboard. No Plotly charts.
2-row KPI grid + operational memo.

Usage:
    from roi_dashboard import render_roi_dashboard
    render_roi_dashboard(num_companies=10, ai_execution_time_seconds=15.0)
"""
from __future__ import annotations

import streamlit as st

# ── Benchmark constants ───────────────────────────────────────────────────────
_HUMAN_SECS_PER_CO = 3_600   # 1 hr per company (conservative first-pass)
_HUMAN_RATE_USD    = 57.69   # $120k/yr ÷ 2,080 hrs

# ── Design tokens ─────────────────────────────────────────────────────────────
_BG_CARD = "#0a0e18"
_BG_HEAD = "#060a12"
_BORDER  = "#1a2535"
_AMBER   = "#e8a020"
_CYAN    = "#00c8e0"
_TEXT1   = "#c8d4e0"
_TEXT3   = "#3a5068"


# ── HTML primitives — all style= attributes are single-line strings ───────────

def _section_label(text: str) -> str:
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
    accent: optional left-border color.
    """
    left_border = f"border-left:2px solid {accent};" if accent else ""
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


# ── Public interface ───────────────────────────────────────────────────────────

def render_roi_dashboard(
    num_companies: int,
    ai_execution_time_seconds: float,
    cumulative_companies: int = 450,
    cumulative_hours_saved: int = 450,
) -> None:
    """
    Institutional Coverage Leverage dashboard — v4.

    Parameters
    ----------
    num_companies : int
        Companies processed in this scan run.
    ai_execution_time_seconds : float
        Wall-clock pipeline time (captured via time.monotonic() in app.py).
    cumulative_companies : int
        All-time total companies screened across all scans (default: 450).
    cumulative_hours_saved : int
        All-time total analyst hours displaced (default: 450).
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

    human_hrs_label = f"{human_hrs_total:.0f}h"
    cumul_weeks     = cumulative_hours_saved / 40   # standard 40hr work week
    cumul_weeks_str = f"~{cumul_weeks:.0f} weeks"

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
    _kpi(b1, "Targets Screened",        str(num_companies),              "this run",                           _TEXT1, "2.2rem")
    _kpi(b2, "Pipeline Execution",      ai_time_label,                   f"{ai_secs_per_co:.1f}s per company", _CYAN,  "2.2rem", _CYAN)
    _kpi(b3, "Analyst Hours Condensed", human_hrs_label,                 "manual screening displaced",         _AMBER, "2.2rem", _AMBER)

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

"""
Institutional Leverage Dashboard — Deal Catcher AI Agent  v2.0
──────────────────────────────────────────────────────────────────────────────
Framing: Unprecedented Deal Velocity & Market Coverage.
Audience: Private Equity Partners, M&A Directors, Hedge Fund Managers.
Aesthetic: Bloomberg Terminal — stark, dense, zero decoration.

Baseline (conservative, unassailable for a first-pass M&A screen):
  • 1 hour analyst time per company  (not 3 — hardens the math against pushback)
  • $57.69 / hr  ($120k/yr ÷ 2,080 hrs)

Usage:
    from roi_dashboard import render_roi_dashboard
    render_roi_dashboard(num_companies=10, ai_execution_time_seconds=87.4)
"""
from __future__ import annotations

import math

import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

# ── Benchmark constants ───────────────────────────────────────────────────────
_HUMAN_SECS_PER_CO  = 3_600    # 1 hr — conservative first-pass screen
_HUMAN_RATE_USD     = 57.69    # USD/hr  ($120k ÷ 2,080 annual hours)
_HUMAN_WORKDAY_HRS  = 9
_AI_COST_USD        = 0.00     # local compute — zero marginal cost

# ── Terminal design tokens ────────────────────────────────────────────────────
# Palette: near-monochrome with two hard signal colours.
# AMBER  = human / baseline  (cost, drag, constraint)
# CYAN   = AI  / advantage   (speed, scale, coverage)
_BG         = "#070b10"
_BG_CELL    = "#0a0e18"         # card background — darker than app canvas
_BG_HEADER  = "#060a12"
_BORDER     = "#1a2535"         # structural border — blue-grey, not white
_BORDER_HI  = "#243347"         # highlighted border
_AMBER      = "#e8a020"         # human baseline — Bloomberg alert amber
_AMBER_DIM  = "rgba(232,160,32,0.12)"
_CYAN       = "#00c8e0"         # AI advantage — colder, more terminal than teal
_CYAN_DIM   = "rgba(0,200,224,0.10)"
_TEXT1      = "#c8d4e0"         # primary text — cool off-white
_TEXT2      = "#6b8099"         # secondary
_TEXT3      = "#3a5068"         # tertiary / labels
_MONO       = "'IBM Plex Mono', 'JetBrains Mono', 'Courier New', monospace"

# ── Bloomberg-terminal CSS ────────────────────────────────────────────────────
_TERMINAL_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@300;400;500;600&family=IBM+Plex+Sans+Condensed:wght@400;500;600;700&display=swap');

/* ── terminal header bar ── */
.ilv-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0.55rem 1rem;
    background: #060a12;
    border: 1px solid #1a2535;
    border-bottom: 1px solid #243347;
    margin-bottom: 1px;
}
.ilv-header-left {
    display: flex;
    align-items: center;
    gap: 0.9rem;
}
.ilv-header-tag {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.55rem;
    font-weight: 600;
    letter-spacing: 0.18em;
    text-transform: uppercase;
    color: #e8a020;
}
.ilv-header-title {
    font-family: 'IBM Plex Sans Condensed', sans-serif;
    font-size: 0.78rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #c8d4e0;
}
.ilv-header-right {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.52rem;
    color: #3a5068;
    letter-spacing: 0.06em;
    text-align: right;
    line-height: 1.5;
}

/* ── KPI cell strip ── */
.ilv-kpi-strip {
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 1px;
    background: #1a2535;
    border: 1px solid #1a2535;
    margin-bottom: 1px;
}
.ilv-kpi-cell {
    background: #0a0e18;
    padding: 0.85rem 1rem;
}
.ilv-kpi-cell:hover { background: #0c1220; }
.ilv-kpi-label {
    font-family: 'IBM Plex Sans Condensed', sans-serif;
    font-size: 0.52rem;
    font-weight: 600;
    letter-spacing: 0.15em;
    text-transform: uppercase;
    color: #3a5068;
    margin-bottom: 0.35rem;
}
.ilv-kpi-value {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 1.55rem;
    font-weight: 500;
    line-height: 1;
    letter-spacing: -0.04em;
    display: block;
    margin-bottom: 0.25rem;
}
.ilv-kpi-sub {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.52rem;
    font-weight: 400;
    color: #3a5068;
    letter-spacing: 0.02em;
}
.v-amber { color: #e8a020; }
.v-cyan  { color: #00c8e0; }
.v-white { color: #c8d4e0; }

/* ── TASK FORCE HERO ── */
.ilv-tf-hero {
    background: #0a0e18;
    border: 1px solid #243347;
    padding: 0.85rem 1rem;
    position: relative;
}
.ilv-tf-label {
    font-family: 'IBM Plex Sans Condensed', sans-serif;
    font-size: 0.52rem;
    font-weight: 600;
    letter-spacing: 0.15em;
    text-transform: uppercase;
    color: #3a5068;
    margin-bottom: 0.35rem;
}
.ilv-tf-value {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 1.55rem;
    font-weight: 500;
    letter-spacing: -0.04em;
    color: #00c8e0;
    line-height: 1;
    display: block;
    margin-bottom: 0.25rem;
}
.ilv-tf-sub {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.52rem;
    color: #3a5068;
}
.ilv-tf-bar-wrap {
    margin-top: 0.6rem;
    height: 2px;
    background: #1a2535;
    border-radius: 0;
    overflow: hidden;
}
.ilv-tf-bar-fill {
    height: 100%;
    background: #00c8e0;
    transition: width 1s ease;
}

/* ── Data table ── */
.ilv-table {
    background: #0a0e18;
    border: 1px solid #1a2535;
    width: 100%;
}
.ilv-table-title {
    font-family: 'IBM Plex Sans Condensed', sans-serif;
    font-size: 0.52rem;
    font-weight: 600;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    color: #3a5068;
    padding: 0.6rem 0.9rem;
    border-bottom: 1px solid #1a2535;
}
.ilv-tr {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0.38rem 0.9rem;
    border-bottom: 1px solid #0f1820;
}
.ilv-tr:last-child { border-bottom: none; }
.ilv-tr:hover { background: #0c1220; }
.ilv-td-label {
    font-family: 'IBM Plex Sans Condensed', sans-serif;
    font-size: 0.7rem;
    font-weight: 400;
    color: #6b8099;
    letter-spacing: 0.01em;
}
.ilv-td-human {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.72rem;
    font-weight: 500;
    color: #e8a020;
    text-align: right;
}
.ilv-td-ai {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.72rem;
    font-weight: 500;
    color: #00c8e0;
    text-align: right;
}
.ilv-td-neutral {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.72rem;
    color: #c8d4e0;
    text-align: right;
}
.ilv-th {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.5rem;
    font-weight: 600;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    padding: 0.38rem 0.9rem;
    border-bottom: 1px solid #1a2535;
    background: #060a12;
}
.ilv-th-human { color: #e8a020; text-align: right; }
.ilv-th-ai    { color: #00c8e0; text-align: right; }
.ilv-th-label { color: #3a5068; }
.ilv-col-3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 0; }

/* ── Executive summary ── */
.ilv-memo {
    background: #0a0e18;
    border: 1px solid #1a2535;
    border-left: 2px solid #00c8e0;
    padding: 1.1rem 1.4rem;
    margin-top: 1px;
}
.ilv-memo-tag {
    font-family: 'IBM Plex Sans Condensed', sans-serif;
    font-size: 0.5rem;
    font-weight: 700;
    letter-spacing: 0.2em;
    text-transform: uppercase;
    color: #3a5068;
    margin-bottom: 0.6rem;
    display: flex;
    align-items: center;
    gap: 0.6rem;
}
.ilv-memo-tag::after {
    content: '';
    flex: 1;
    height: 1px;
    background: #1a2535;
}
.ilv-memo-body {
    font-family: 'IBM Plex Sans Condensed', sans-serif;
    font-size: 0.88rem;
    font-weight: 400;
    color: #6b8099;
    line-height: 1.8;
    margin: 0;
    letter-spacing: 0.01em;
}
.ilv-memo-body strong { color: #c8d4e0; font-weight: 600; }
.ilv-memo-body .hl-amber { color: #e8a020; font-weight: 600; }
.ilv-memo-body .hl-cyan  { color: #00c8e0; font-weight: 600; }

/* ── Section gap ── */
.ilv-gap { height: 1px; background: #1a2535; margin: 0; }
</style>
"""


def render_roi_dashboard(
    num_companies: int,
    ai_execution_time_seconds: float,
) -> None:
    """
    Institutional Leverage Dashboard.

    Parameters
    ----------
    num_companies : int
        Companies processed in the scan run.
    ai_execution_time_seconds : float
        Wall-clock pipeline execution time (captured via time.monotonic()).
    """
    if num_companies <= 0:
        return

    # ── Calculations ─────────────────────────────────────────────────────────
    ai_secs          = max(ai_execution_time_seconds, 0.1)
    ai_secs_per_co   = ai_secs / num_companies

    human_secs_total = num_companies * _HUMAN_SECS_PER_CO
    human_hrs_total  = human_secs_total / 3_600
    human_days_total = human_hrs_total / _HUMAN_WORKDAY_HRS
    capital_leverage = human_hrs_total * _HUMAN_RATE_USD

    # Coverage rate: companies per minute
    co_per_min       = num_companies / (ai_secs / 60)

    # Time to screen 100 targets at current AI rate (for comparison table)
    time_100_ai_secs = (ai_secs / num_companies) * 100

    # Time formatting
    if ai_secs < 60:
        ai_time_label = f"{ai_secs:.1f}s"
    else:
        ai_time_label = f"{ai_secs / 60:.1f} min"

    # ── CSS ───────────────────────────────────────────────────────────────────
    st.markdown(_TERMINAL_CSS, unsafe_allow_html=True)

    # ── Terminal header bar ───────────────────────────────────────────────────
    st.markdown(
        f"""
        <div class="ilv-header">
          <div class="ilv-header-left">
            <span class="ilv-header-tag">DEAL CATCHER AI</span>
            <span class="ilv-header-title">Institutional Coverage Leverage</span>
          </div>
          <div class="ilv-header-right">
            Senior M&A Analyst · $120k/yr · 1hr/co. baseline<br>
            {num_companies} companies · {ai_time_label} pipeline
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ── KPI strip (5 cells) ───────────────────────────────────────────────────
    st.markdown(
        f"""
        <div class="ilv-kpi-strip">
          <div class="ilv-kpi-cell">
            <div class="ilv-kpi-label">Coverage Batch</div>
            <span class="ilv-kpi-value v-white">{num_companies}</span>
            <span class="ilv-kpi-sub">companies screened</span>
          </div>
          <div class="ilv-kpi-cell">
            <div class="ilv-kpi-label">Pipeline Duration</div>
            <span class="ilv-kpi-value v-cyan">{ai_time_label}</span>
            <span class="ilv-kpi-sub">{ai_secs_per_co:.1f}s per company</span>
          </div>
          <div class="ilv-kpi-cell">
            <div class="ilv-kpi-label">Analyst Hours Displaced</div>
            <span class="ilv-kpi-value v-amber">{human_hrs_total:.0f}h</span>
            <span class="ilv-kpi-sub">{human_days_total:.1f} workdays equiv.</span>
          </div>
          <div class="ilv-kpi-cell">
            <div class="ilv-kpi-label">Operational Cap. Leverage</div>
            <span class="ilv-kpi-value v-amber">${capital_leverage:,.0f}</span>
            <span class="ilv-kpi-sub">${_HUMAN_RATE_USD}/hr · $0.00 AI cost</span>
          </div>
          <div class="ilv-kpi-cell" style="border-left:2px solid #243347;">
            <div class="ilv-kpi-label">Analyst Hours Condensed</div>
            <span class="ilv-kpi-value v-amber">{human_hrs_total:.0f}h</span>
            <span class="ilv-kpi-sub">into {ai_time_label} pipeline</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ── Task Force Hero + Data Table ──────────────────────────────────────────
    st.markdown("<div class='ilv-gap'></div>", unsafe_allow_html=True)
    hero_col, table_col = st.columns([2, 3], gap="small")

    with hero_col:
        st.markdown(
            f"""
            <div class="ilv-tf-hero">
              <div class="ilv-tf-label">Analyst Hours Condensed</div>
              <span class="ilv-tf-value v-amber">{human_hrs_total:.0f}h</span>
              <span class="ilv-tf-sub">screened in {ai_time_label} · $0.00 compute cost</span>
              <div class="ilv-tf-bar-wrap">
                <div class="ilv-tf-bar-fill" style="width:100%"></div>
              </div>
            </div>
            <div style="height:1px;background:#1a2535;"></div>
            <div class="ilv-tf-hero" style="margin-top:1px;">
              <div class="ilv-tf-label">Coverage Rate</div>
              <span class="ilv-tf-value">{co_per_min:.1f}</span>
              <span class="ilv-tf-sub">companies / minute</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with table_col:
        per_co_human_cost = (_HUMAN_SECS_PER_CO / 3600) * _HUMAN_RATE_USD
        st.markdown(
            f"""
            <div class="ilv-table">
              <div class="ilv-table-title">Comparative Analysis · Human vs. AI Pipeline</div>
              <div class="ilv-col-3" style="
                border-bottom:1px solid #1a2535;background:#060a12;
                padding:0.38rem 0.9rem;
              ">
                <span class="ilv-th ilv-th-label">Metric</span>
                <span class="ilv-th ilv-th-human">Human Analyst</span>
                <span class="ilv-th ilv-th-ai">AI Pipeline</span>
              </div>
              <div class="ilv-col-3 ilv-tr">
                <span class="ilv-td-label">Time per company</span>
                <span class="ilv-td-human">3,600s (1hr)</span>
                <span class="ilv-td-ai">{ai_secs_per_co:.1f}s</span>
              </div>
              <div class="ilv-col-3 ilv-tr">
                <span class="ilv-td-label">Total processing time</span>
                <span class="ilv-td-human">{human_hrs_total:.0f}h</span>
                <span class="ilv-td-ai">{ai_time_label}</span>
              </div>
              <div class="ilv-col-3 ilv-tr">
                <span class="ilv-td-label">Cost per company</span>
                <span class="ilv-td-human">${per_co_human_cost:.2f}</span>
                <span class="ilv-td-ai">$0.00</span>
              </div>
              <div class="ilv-col-3 ilv-tr">
                <span class="ilv-td-label">Total batch cost</span>
                <span class="ilv-td-human">${capital_leverage:,.2f}</span>
                <span class="ilv-td-ai">$0.00</span>
              </div>
              <div class="ilv-col-3 ilv-tr">
                <span class="ilv-td-label">Screen 100 targets</span>
                <span class="ilv-td-human">100h analyst time</span>
                <span class="ilv-td-ai">{time_100_ai_secs:.0f}s pipeline</span>
              </div>
              <div class="ilv-col-3 ilv-tr">
                <span class="ilv-td-label">Analyst days consumed</span>
                <span class="ilv-td-human">{human_days_total:.1f} days</span>
                <span class="ilv-td-ai">0 days</span>
              </div>
              <div class="ilv-col-3 ilv-tr">
                <span class="ilv-td-label">Annual cost (250 scans/yr)</span>
                <span class="ilv-td-human">${capital_leverage * 250:,.0f}</span>
                <span class="ilv-td-ai">$0</span>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # ── Velocity / Coverage chart ─────────────────────────────────────────────
    st.markdown("<div class='ilv-gap' style='margin-top:1px;'></div>", unsafe_allow_html=True)
    _render_coverage_chart(
        num_companies=num_companies,
        human_secs=human_secs_total,
        ai_secs=ai_secs,
        capital_leverage=capital_leverage,
    )

    # ── Memo ──────────────────────────────────────────────────────────────────
    st.markdown(
        f"""
        <div class="ilv-memo">
          <div class="ilv-memo-tag">Operational Assessment · Coverage Leverage Analysis</div>
          <p class="ilv-memo-body">
            This scan processed
            <span class="hl-amber">{num_companies} distressed M&A targets</span>
            in <span class="hl-cyan">{ai_time_label}</span>,
            condensing <span class="hl-amber">{human_hrs_total:.0f} analyst-hours</span>
            of financial screening into a single automated pipeline pass.
            Against a conservative benchmark of one analyst-hour per company
            at the $120,000/yr compensation level ($57.69/hr),
            this batch preserves
            <span class="hl-amber">${capital_leverage:,.0f}</span>
            in operational capital —
            <strong>${capital_leverage * 250:,.0f}</strong> annualised at 250 scans per year.
            At <strong>{co_per_min:.1f} companies screened per minute</strong>,
            the pipeline enables a breadth of first-pass deal sourcing
            that scales independently of headcount.
            Marginal compute cost: <strong>$0.00</strong>.
            The binding constraint on deal flow is no longer analytical bandwidth.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ── Chart renderer ────────────────────────────────────────────────────────────

def _render_coverage_chart(
    num_companies: int,
    human_secs: float,
    ai_secs: float,
    capital_leverage: float,
) -> None:
    """
    Two side-by-side Plotly charts:
      Left  — Analyst Hours Condensed (log-scale horizontal bars: human hours vs AI seconds)
      Right — Operational Capital Leverage (linear bar: human cost vs AI $0.00)
    """
    AI_FLOOR = 0.0001   # log-scale floor for AI time bar

    fig = make_subplots(
        rows=1,
        cols=2,
        horizontal_spacing=0.10,
        column_widths=[0.55, 0.45],
    )

    # ── LEFT: Time comparison (log scale) ────────────────────────────────────
    fig.add_trace(
        go.Bar(
            orientation="h",
            x=[human_secs / 3600, max(ai_secs / 3600, AI_FLOOR)],
            y=["HUMAN ANALYST TEAM", "AI PIPELINE"],
            marker=dict(
                color=[_AMBER_DIM, _CYAN_DIM],
                line=dict(color=[_AMBER, _CYAN], width=1),
            ),
            text=[
                f"{human_secs / 3600:.0f}h&nbsp;&nbsp;",
                f"{ai_secs:.1f}s&nbsp;&nbsp;",
            ],
            textposition="outside",
            textfont=dict(family=_MONO, size=10, color=[_AMBER, _CYAN]),
            cliponaxis=False,
        ),
        row=1, col=1,
    )

    # ── RIGHT: Capital leverage per scan (linear) ─────────────────────────────
    COST_FLOOR = 0.01   # linear floor so AI bar renders as a hairline
    fig.add_trace(
        go.Bar(
            orientation="h",
            x=[capital_leverage, COST_FLOOR],
            y=["HUMAN ANALYST COST", "AI PIPELINE COST"],
            marker=dict(
                color=[_AMBER_DIM, _CYAN_DIM],
                line=dict(color=[_AMBER, _CYAN], width=1),
            ),
            text=[
                f"${capital_leverage:,.2f}&nbsp;&nbsp;",
                "$0.00&nbsp;&nbsp;",
            ],
            textposition="outside",
            textfont=dict(family=_MONO, size=10, color=[_AMBER, _CYAN]),
            cliponaxis=False,
        ),
        row=1, col=2,
    )

    # ── Shared axis style ─────────────────────────────────────────────────────
    axis_common = dict(
        showgrid=False,
        zeroline=False,
        showline=False,
        showticklabels=False,
        tickfont=dict(family=_MONO, size=9, color=_TEXT3),
    )
    yaxis_common = {
        **axis_common,
        "tickfont": dict(family=_MONO, size=8.5, color=_TEXT2),
        "showticklabels": True,
    }

    fig.update_layout(
        paper_bgcolor=_BG_CELL,
        plot_bgcolor=_BG_CELL,
        font=dict(family=_MONO, color=_TEXT1, size=10),
        margin=dict(l=10, r=80, t=36, b=10),
        showlegend=False,
        bargap=0.45,
        annotations=[
            # Left chart title
            dict(
                text="ANALYST HOURS CONDENSED  (log scale · hours)",
                x=0.0, y=1.08, xref="paper", yref="paper",
                showarrow=False,
                font=dict(size=8, color=_TEXT3, family=_MONO),
                xanchor="left",
            ),
            # Right chart title
            dict(
                text="OPERATIONAL CAPITAL PER SCAN  (USD)",
                x=0.62, y=1.08, xref="paper", yref="paper",
                showarrow=False,
                font=dict(size=8, color=_TEXT3, family=_MONO),
                xanchor="left",
            ),
            # Capital callout
            dict(
                text=f"${capital_leverage:,.0f}<br>PRESERVED",
                x=0.83, y=0.82, xref="paper", yref="paper",
                showarrow=False,
                font=dict(size=11, color=_AMBER, family=_MONO),
                bgcolor="rgba(232,160,32,0.06)",
                bordercolor=_AMBER,
                borderwidth=1,
                borderpad=8,
                align="center",
            ),
        ],
    )

    # Left: log scale x
    fig.update_xaxes(type="log", **axis_common, row=1, col=1)
    fig.update_yaxes(**yaxis_common, row=1, col=1)

    # Right: linear x
    fig.update_xaxes(**axis_common, row=1, col=2)
    fig.update_yaxes(**yaxis_common, row=1, col=2)

    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

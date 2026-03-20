import streamlit as st
import os
import subprocess
import re
import time
from dotenv import load_dotenv, set_key
from roi_dashboard import render_roi_dashboard

# ── MUST be the very first Streamlit call ──
st.set_page_config(
    page_title="Deal Catcher | M&A Intelligence",
    page_icon="◈",
    layout="centered",
    initial_sidebar_state="collapsed",
)

ENV_PATH = ".env"
load_dotenv(ENV_PATH)

# ══════════════════════════════════════════════════════════════
#  AUTH GATE  — must run before any other UI is rendered
# ══════════════════════════════════════════════════════════════
from auth_gate import require_auth, render_signout_button  # noqa: E402

if not require_auth():
    st.stop()

# ══════════════════════════════════════════════════════════════
#  PREMIUM DARK MODE CSS
# ══════════════════════════════════════════════════════════════
st.markdown(
    """
    <style>
    /* ── CHROME RESET ── */
    #MainMenu, header, footer { visibility: hidden; }
    .block-container {
        padding-top: 2.5rem;
        padding-bottom: 3rem;
        max-width: 860px;
    }

    /* ── GLOBAL BACKGROUND ── */
    .stApp {
        background: #070b10;
        background-image:
            radial-gradient(ellipse at 15% 40%, rgba(0, 212, 160, 0.04) 0%, transparent 55%),
            radial-gradient(ellipse at 85% 10%, rgba(0, 160, 255, 0.03) 0%, transparent 50%);
    }

    /* ── TYPOGRAPHY BASE ── */
    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        color: #dde3ed;
    }

    /* ── HERO HEADER ── */
    .hero-wrap { margin-bottom: 0.2rem; }
    .hero-title {
        font-size: 3rem;
        font-weight: 800;
        letter-spacing: -0.03em;
        line-height: 1.05;
        background: linear-gradient(130deg, #ffffff 30%, #00d4aa 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
        margin-bottom: 0.35rem;
    }
    .hero-sub {
        font-size: 0.9rem;
        color: #4e5f72;
        letter-spacing: 0.015em;
        font-weight: 400;
    }

    /* ── DIVIDER ── */
    hr {
        border: none !important;
        border-top: 1px solid rgba(255,255,255,0.055) !important;
        margin: 1.6rem 0 !important;
    }

    /* ── LANGUAGE TOGGLE PILL ── */
    .lang-container .stRadio > label { display: none; }
    .lang-container .stRadio [data-baseweb="radio-group"] {
        flex-direction: row;
        gap: 0.2rem;
        background: #0c1219;
        border: 1px solid rgba(255,255,255,0.08);
        border-radius: 8px;
        padding: 4px;
        display: inline-flex;
    }
    .lang-container .stRadio [data-baseweb="radio"] {
        background: transparent;
        border-radius: 6px;
        padding: 4px 14px;
        transition: background 0.2s;
    }
    .lang-container .stRadio label {
        font-size: 0.78rem !important;
        font-weight: 600 !important;
        letter-spacing: 0.04em !important;
        color: #4e5f72 !important;
        cursor: pointer;
    }

    /* ── SECTION LABEL (replaces st.subheader) ── */
    .section-label {
        font-size: 0.68rem;
        font-weight: 700;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: #00d4aa;
        margin-bottom: 1.1rem;
        display: flex;
        align-items: center;
        gap: 0.5rem;
    }
    .section-label::after {
        content: '';
        flex: 1;
        height: 1px;
        background: rgba(0,212,160,0.15);
    }

    /* ── TABS ── */
    .stTabs [data-baseweb="tab-list"] {
        background: transparent;
        border-bottom: 1px solid rgba(255,255,255,0.07);
        gap: 0;
        padding: 0;
    }
    .stTabs [data-baseweb="tab"] {
        background: transparent;
        border: none;
        border-bottom: 2px solid transparent;
        color: #4e5f72;
        font-size: 0.78rem;
        font-weight: 600;
        padding: 0.8rem 1.4rem;
        letter-spacing: 0.07em;
        text-transform: uppercase;
        margin-bottom: -1px;
        transition: color 0.2s ease;
    }
    .stTabs [data-baseweb="tab"]:hover { color: #a0b0c0; }
    .stTabs [aria-selected="true"] {
        color: #00d4aa !important;
        border-bottom-color: #00d4aa !important;
        background: transparent !important;
    }
    .stTabs [data-baseweb="tab-panel"] { padding: 1.8rem 0 0; }

    /* ── FIELD LABELS ── */
    .stTextInput > label,
    .stNumberInput > label,
    .stSelectbox > label,
    .stSlider > label,
    .stToggle > label,
    div[data-testid="stWidgetLabel"] > label,
    div[data-testid="stWidgetLabel"] > p {
        color: #7a8fa6 !important;
        font-size: 0.8rem !important;
        font-weight: 500 !important;
        letter-spacing: 0.01em !important;
        margin-bottom: 0.3rem !important;
    }

    /* ── TEXT & NUMBER INPUTS ── */
    .stTextInput > div > div > input,
    .stNumberInput > div > div > input {
        background: #0c1219 !important;
        border: 1px solid rgba(255,255,255,0.09) !important;
        border-radius: 8px !important;
        color: #dde3ed !important;
        font-size: 0.9rem !important;
        padding: 0.58rem 0.9rem !important;
        transition: border-color 0.18s ease, box-shadow 0.18s ease;
        caret-color: #00d4aa;
    }
    .stTextInput > div > div > input:focus,
    .stNumberInput > div > div > input:focus {
        border-color: #00d4aa !important;
        box-shadow: 0 0 0 3px rgba(0, 212, 160, 0.1) !important;
        outline: none !important;
    }

    /* number input +/- buttons */
    .stNumberInput button {
        background: #0c1219 !important;
        border-color: rgba(255,255,255,0.09) !important;
        color: #00d4aa !important;
        font-weight: 700 !important;
        transition: background 0.15s;
    }
    .stNumberInput button:hover {
        background: #0f1c28 !important;
    }

    /* ── SELECTBOX ── */
    .stSelectbox [data-baseweb="select"] > div {
        background: #0c1219 !important;
        border: 1px solid rgba(255,255,255,0.09) !important;
        border-radius: 8px !important;
        color: #dde3ed !important;
    }
    .stSelectbox [data-baseweb="select"] svg { fill: #4e5f72; }

    /* ── SLIDER ── */
    .stSlider [data-baseweb="slider"] [role="slider"] {
        background-color: #00d4aa !important;
        border-color: #00d4aa !important;
        box-shadow: 0 0 0 4px rgba(0,212,160,0.18) !important;
    }
    .stSlider [data-baseweb="slider"] [data-testid="stThumbValue"] {
        color: #00d4aa !important;
        font-weight: 700 !important;
        font-size: 0.8rem !important;
    }
    /* track fill */
    .stSlider [data-baseweb="slider"] > div > div > div:first-child {
        background: rgba(255,255,255,0.07) !important;
    }
    .stSlider [data-baseweb="slider"] > div > div > div:nth-child(2) {
        background: #00d4aa !important;
    }

    /* ── TOGGLE ── */
    .stToggle > div > div {
        background: rgba(255,255,255,0.07) !important;
    }
    input[type="checkbox"]:checked ~ div,
    input[type="checkbox"]:checked + div {
        background: #00d4aa !important;
    }

    /* ── CAPTION ── */
    .stCaption, div[data-testid="stCaptionContainer"] p {
        color: #00b890 !important;
        font-size: 0.78rem !important;
        font-weight: 600 !important;
        letter-spacing: 0.01em !important;
    }

    /* ── METRIC CARDS ── */
    div[data-testid="metric-container"] {
        background: #0c1219;
        border: 1px solid rgba(255,255,255,0.07);
        border-radius: 12px;
        padding: 1.1rem 1.3rem;
    }
    div[data-testid="stMetricValue"] > div {
        font-size: 2.1rem !important;
        font-weight: 800 !important;
        color: #00d4aa !important;
        letter-spacing: -0.02em !important;
    }
    div[data-testid="stMetricLabel"] > div {
        font-size: 0.7rem !important;
        font-weight: 700 !important;
        letter-spacing: 0.1em !important;
        text-transform: uppercase !important;
        color: #4e5f72 !important;
    }

    /* ── PRIMARY BUTTON (RUN) ── */
    div[data-testid="stButton"] > button[kind="primary"] {
        background: linear-gradient(130deg, #00d4aa 0%, #009e7e 100%) !important;
        border: none !important;
        border-radius: 10px !important;
        color: #060d0a !important;
        font-size: 0.88rem !important;
        font-weight: 800 !important;
        letter-spacing: 0.07em !important;
        padding: 0.85rem 2rem !important;
        text-transform: uppercase !important;
        box-shadow: 0 4px 28px rgba(0, 212, 160, 0.22) !important;
        transition: all 0.2s ease !important;
    }
    div[data-testid="stButton"] > button[kind="primary"]:hover {
        transform: translateY(-2px) !important;
        box-shadow: 0 8px 36px rgba(0, 212, 160, 0.38) !important;
    }
    div[data-testid="stButton"] > button[kind="primary"]:active {
        transform: translateY(0) !important;
    }

    /* ── SECONDARY BUTTON ── */
    div[data-testid="stButton"] > button[kind="secondary"] {
        background: transparent !important;
        border: 1px solid rgba(255,255,255,0.13) !important;
        border-radius: 8px !important;
        color: #7a8fa6 !important;
        font-size: 0.78rem !important;
        font-weight: 600 !important;
        letter-spacing: 0.04em !important;
        transition: border-color 0.15s, color 0.15s !important;
    }
    div[data-testid="stButton"] > button[kind="secondary"]:hover {
        border-color: #00d4aa !important;
        color: #00d4aa !important;
        background: rgba(0,212,160,0.05) !important;
    }

    /* ── ALERTS ── */
    div[data-testid="stAlert"][data-type="success"] {
        background: rgba(0, 212, 160, 0.07) !important;
        border: 1px solid rgba(0, 212, 160, 0.22) !important;
        border-radius: 10px !important;
        color: #00d4aa !important;
    }
    div[data-testid="stAlert"][data-type="warning"] {
        background: rgba(245, 158, 11, 0.07) !important;
        border: 1px solid rgba(245, 158, 11, 0.22) !important;
        border-radius: 10px !important;
    }
    div[data-testid="stAlert"][data-type="error"] {
        background: rgba(239, 68, 68, 0.07) !important;
        border: 1px solid rgba(239, 68, 68, 0.2) !important;
        border-radius: 10px !important;
    }

    /* ── STATUS WIDGET ── */
    div[data-testid="stStatusWidget"] {
        background: #0c1219 !important;
        border: 1px solid rgba(255,255,255,0.07) !important;
        border-radius: 10px !important;
    }

    /* ── EXPANDER ── */
    div[data-testid="stExpander"] > details {
        background: #0c1219 !important;
        border: 1px solid rgba(255,255,255,0.07) !important;
        border-radius: 10px !important;
    }
    div[data-testid="stExpander"] summary {
        color: #4e5f72 !important;
        font-size: 0.78rem !important;
        font-weight: 600 !important;
        letter-spacing: 0.05em !important;
        text-transform: uppercase !important;
        padding: 0.7rem 1rem !important;
    }
    div[data-testid="stExpander"] summary:hover { color: #7a8fa6 !important; }

    /* ── CODE BLOCK ── */
    .stCode {
        background: #060b10 !important;
        border-radius: 8px !important;
        font-size: 0.75rem !important;
    }

    /* ── SCROLLBAR ── */
    ::-webkit-scrollbar { width: 4px; height: 4px; }
    ::-webkit-scrollbar-track { background: transparent; }
    ::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.08); border-radius: 2px; }
    ::-webkit-scrollbar-thumb:hover { background: #00d4aa; }

    /* ── INFO PILL (custom HTML component) ── */
    .info-pill {
        display: inline-flex;
        align-items: center;
        gap: 0.4rem;
        background: rgba(0,212,160,0.08);
        border: 1px solid rgba(0,212,160,0.18);
        border-radius: 20px;
        padding: 0.25rem 0.75rem;
        font-size: 0.74rem;
        font-weight: 600;
        color: #00d4aa;
        letter-spacing: 0.04em;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ══════════════════════════════════════════════════════════════
#  i18n STRINGS
# ══════════════════════════════════════════════════════════════
I18N = {
    "English": {
        "title": "Deal Catcher M&A",
        "intro": "Configure the search strategy and launch the market scan.",
        "tab1": "Market & Targets",
        "tab2": "Outreach Engine",
        "tab3": "Executive Report",
        "tab1_label": "Search Criteria",
        "keywords_label": "Keywords (comma-separated)",
        "keywords_help": "Example: Tanklager, Mineralöltransporte, Energiehandel",
        "keywords_placeholder": "e.g. Tanklager, Mineralöl",
        "batch_label": "Search Volume — companies per run",
        "batch_help": "Higher values consume more API credits and increase runtime.",
        "max_income_label": "Maximum Net Income (EUR)",
        "max_income_help": "Upper bound for a company to be considered a distressed target.",
        "max_income_caption": "Threshold: € {value:,}",
        "tab2_label": "AI Configuration",
        "gen_drafts_label": "Generate outreach email drafts",
        "min_score_label": "Minimum distress score to generate a draft",
        "draft_lang_label": "Draft language",
        "draft_lang_de": "German (de)",
        "draft_lang_en": "English (en)",
        "tab3_label": "Report Delivery",
        "send_email_label": "Send executive report by email on completion",
        "email_to_label": "Recipient email address",
        "run_button": "Launch Market Scan",
        "settings_saved": "Configuration saved. Engaging engines...",
        "spinner": "Scanning market · Calculating distress scores · Drafting outreach...",
        "status_init": "INITIALIZING DEAL CATCHER",
        "step1": "Step 1 / 4 — Fetching market data via OpenRegister API",
        "step2": "Step 2 / 4 — Running distress score calculations",
        "step3": "Step 3 / 4 — LLM drafting personalized outreach emails",
        "step4": "Step 4 / 4 — Compiling Executive Report",
        "status_complete": "SCAN COMPLETE",
        "status_error": "Analysis encountered an issue",
        "summary_success": "Mission accomplished. Executive Report delivered.",
        "summary_no_report": "Scan complete — no companies matched the strict criteria. No report dispatched.",
        "raw_logs_expander": "View Raw Developer Logs",
        "error_run": "Execution finished with errors. See logs below.",
        "error_start": "Error starting process: {e}",
    },
    "Deutsch": {
        "title": "Deal Catcher M&A",
        "intro": "Suchstrategie konfigurieren und Marktscan starten.",
        "tab1": "Markt & Zielunternehmen",
        "tab2": "Outreach-Engine",
        "tab3": "Executive Report",
        "tab1_label": "Suchkriterien",
        "keywords_label": "Schlagwörter (kommagetrennt)",
        "keywords_help": "Beispiel: Tanklager, Mineralöltransporte, Energiehandel",
        "keywords_placeholder": "z.B. Tanklager, Mineralöl",
        "batch_label": "Suchvolumen — Unternehmen pro Durchlauf",
        "batch_help": "Höhere Werte verbrauchen mehr API-Credits und erhöhen die Laufzeit.",
        "max_income_label": "Maximaler Jahresüberschuss (EUR)",
        "max_income_help": "Obere Grenze, damit ein Unternehmen als distressed Ziel gilt.",
        "max_income_caption": "Grenzwert: € {value:,}",
        "tab2_label": "KI-Konfiguration",
        "gen_drafts_label": "Outreach-E-Mail-Entwürfe generieren",
        "min_score_label": "Mindest-Distress-Score für Entwurf",
        "draft_lang_label": "Sprache der Entwürfe",
        "draft_lang_de": "Deutsch (de)",
        "draft_lang_en": "Englisch (en)",
        "tab3_label": "Berichtversand",
        "send_email_label": "Executive Report nach Abschluss per E-Mail versenden",
        "email_to_label": "E-Mail-Empfänger",
        "run_button": "Marktscan starten",
        "settings_saved": "Konfiguration gespeichert. Analyse wird gestartet...",
        "spinner": "Markt wird gescannt · Distress-Scores werden berechnet · Entwürfe werden erstellt...",
        "status_init": "DEAL CATCHER WIRD INITIALISIERT",
        "step1": "Schritt 1 / 4 — Marktdaten über OpenRegister API abrufen",
        "step2": "Schritt 2 / 4 — Distress-Scores berechnen",
        "step3": "Schritt 3 / 4 — KI erstellt personalisierte Outreach-Entwürfe",
        "step4": "Schritt 4 / 4 — Executive Report zusammenstellen",
        "status_complete": "SCAN ABGESCHLOSSEN",
        "status_error": "Bei der Analyse ist ein Fehler aufgetreten",
        "summary_success": "Mission erfüllt. Executive Report wurde zugestellt.",
        "summary_no_report": "Scan abgeschlossen — keine Unternehmen erfüllten die Kriterien. Kein Bericht versendet.",
        "raw_logs_expander": "Raw Developer Logs anzeigen",
        "error_run": "Ausführung mit Fehlern beendet. Logs unten einsehen.",
        "error_start": "Fehler beim Starten: {e}",
    },
}

# ══════════════════════════════════════════════════════════════
#  LANGUAGE SELECTOR  (top-right, pill style)
# ══════════════════════════════════════════════════════════════
spacer_col, lang_col, user_col = st.columns([4, 1, 1])
with lang_col:
    st.markdown('<div class="lang-container">', unsafe_allow_html=True)
    ui_lang = st.radio(
        "Language / Sprache",
        options=["EN", "DE"],
        index=1,
        horizontal=True,
        label_visibility="collapsed",
    )
    st.markdown("</div>", unsafe_allow_html=True)
with user_col:
    render_signout_button("↩ Sign out")

T = I18N["English"] if ui_lang == "EN" else I18N["Deutsch"]

# ══════════════════════════════════════════════════════════════
#  HERO HEADER
# ══════════════════════════════════════════════════════════════
st.markdown(
    f"""
    <div class="hero-wrap">
        <div class="hero-title">{T["title"]}</div>
        <div class="hero-sub">{T["intro"]}</div>
    </div>
    """,
    unsafe_allow_html=True,
)
st.divider()

# ══════════════════════════════════════════════════════════════
#  CONFIGURATION TABS
# ══════════════════════════════════════════════════════════════
tab1, tab2, tab3 = st.tabs([T["tab1"], T["tab2"], T["tab3"]])

# ── TAB 1: Market & Targets ────────────────────────────────
with tab1:
    st.markdown(f'<div class="section-label">{T["tab1_label"]}</div>', unsafe_allow_html=True)

    current_keywords = os.getenv("TARGET_KEYWORDS", "")
    target_keywords = st.text_input(
        T["keywords_label"],
        value=current_keywords,
        help=T["keywords_help"],
        placeholder=T["keywords_placeholder"],
    )

    current_batch = int(os.getenv("SEARCH_BATCH_SIZE", "10"))
    search_batch_size = st.slider(
        T["batch_label"],
        min_value=5,
        max_value=30,
        value=current_batch,
        help=T["batch_help"],
    )

    st.markdown("<br>", unsafe_allow_html=True)

    current_max_income = int(os.getenv("MAX_NET_INCOME_EUR", "1000000"))
    max_net_income_eur = st.number_input(
        T["max_income_label"],
        min_value=0,
        max_value=10_000_000,
        step=100_000,
        value=current_max_income,
        help=T["max_income_help"],
    )
    st.caption(T["max_income_caption"].format(value=int(max_net_income_eur)))

# ── TAB 2: Outreach Engine ─────────────────────────────────
with tab2:
    st.markdown(f'<div class="section-label">{T["tab2_label"]}</div>', unsafe_allow_html=True)

    current_gen_drafts = os.getenv("GENERATE_OUTREACH_DRAFTS", "true").lower() == "true"
    gen_drafts = st.toggle(T["gen_drafts_label"], value=current_gen_drafts)

    current_min_score = int(os.getenv("OUTREACH_MIN_SCORE", "50"))
    outreach_min_score = st.slider(
        T["min_score_label"],
        min_value=0,
        max_value=100,
        value=current_min_score,
    )

    st.markdown("<br>", unsafe_allow_html=True)

    current_lang = os.getenv("OUTREACH_DRAFT_LANGUAGE", "de")
    lang_index = 0 if current_lang == "de" else 1
    draft_lang = st.selectbox(
        T["draft_lang_label"],
        options=["de", "en"],
        index=lang_index,
        format_func=lambda x: T["draft_lang_de"] if x == "de" else T["draft_lang_en"],
    )

# ── TAB 3: Executive Report ────────────────────────────────
with tab3:
    st.markdown(f'<div class="section-label">{T["tab3_label"]}</div>', unsafe_allow_html=True)

    current_send_email = os.getenv("SEND_EMAIL", "true").lower() == "true"
    send_email = st.toggle(T["send_email_label"], value=current_send_email)

    current_email_to = os.getenv("EMAIL_TO", "")
    email_to = st.text_input(
        T["email_to_label"],
        value=current_email_to,
        placeholder="you@example.com",
    )

st.divider()

# ══════════════════════════════════════════════════════════════
#  RUN BUTTON  &  EXECUTION ENGINE
# ══════════════════════════════════════════════════════════════
if st.button(T["run_button"], use_container_width=True, type="primary"):

    # 1. Persist settings to .env (non-destructively)
    set_key(ENV_PATH, "TARGET_KEYWORDS", target_keywords)
    set_key(ENV_PATH, "SEARCH_BATCH_SIZE", str(search_batch_size))
    set_key(ENV_PATH, "MAX_NET_INCOME_EUR", str(max_net_income_eur))
    set_key(ENV_PATH, "GENERATE_OUTREACH_DRAFTS", "true" if gen_drafts else "false")
    set_key(ENV_PATH, "OUTREACH_MIN_SCORE", str(outreach_min_score))
    set_key(ENV_PATH, "OUTREACH_DRAFT_LANGUAGE", draft_lang)
    set_key(ENV_PATH, "SEND_EMAIL", "true" if send_email else "false")
    set_key(ENV_PATH, "EMAIL_TO", email_to)

    st.success(T["settings_saved"])

    # 2. Launch main.py and stream output
    _scan_start = time.monotonic()
    with st.spinner(T["spinner"]):
        try:
            process = subprocess.Popen(
                ["python", "main.py"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True,
            )

            logs = ""
            companies_found = 0
            email_sent = False
            no_results = False
            current_step = 0

            with st.status(T["status_init"], expanded=True) as status:
                progress_line = st.empty()
                progress_line.markdown(
                    f"<span style='color:#4e5f72;font-size:0.84rem'>{T['step1']}</span>",
                    unsafe_allow_html=True,
                )

                for line in process.stdout:
                    logs += line
                    low = (line or "").lower()

                    # ── Step detection ──
                    if (("search" in low) or ("openregister" in low)) and current_step < 1:
                        current_step = 1
                        progress_line.markdown(
                            f"<span style='color:#00d4aa;font-size:0.84rem;font-weight:600'>{T['step1']}</span>",
                            unsafe_allow_html=True,
                        )
                    elif (("score" in low) or ("calculat" in low)) and current_step < 2:
                        current_step = 2
                        progress_line.markdown(
                            f"<span style='color:#00d4aa;font-size:0.84rem;font-weight:600'>{T['step2']}</span>",
                            unsafe_allow_html=True,
                        )
                    elif (("draft" in low) or ("llm" in low) or ("outreach" in low)) and current_step < 3:
                        current_step = 3
                        progress_line.markdown(
                            f"<span style='color:#00d4aa;font-size:0.84rem;font-weight:600'>{T['step3']}</span>",
                            unsafe_allow_html=True,
                        )
                    elif (("email" in low) or ("send" in low) or ("report" in low)) and current_step < 4:
                        current_step = 4
                        progress_line.markdown(
                            f"<span style='color:#00d4aa;font-size:0.84rem;font-weight:600'>{T['step4']}</span>",
                            unsafe_allow_html=True,
                        )

                    # ── Outcome tracking ──
                    if ("no results" in low) or ("0 companies" in low) or ("0 company" in low):
                        no_results = True
                    if "email sent" in low:
                        email_sent = True
                    if ("email send failed" in low) or ("was not sent" in low):
                        email_sent = False

                    # ── Company count extraction ──
                    m = re.search(r"→\s*(\d+)\s+companies?\s+loaded", line)
                    if m:
                        try:
                            companies_found = int(m.group(1))
                        except ValueError:
                            pass

            process.wait()
            _scan_elapsed = time.monotonic() - _scan_start

            if process.returncode == 0:
                status.update(state="complete", label=T["status_complete"])

                # ── Summary metrics ──
                if companies_found > 0:
                    m_col1, m_col2, m_col3 = st.columns(3)
                    with m_col1:
                        st.metric(label="Companies Scanned", value=companies_found)
                    with m_col2:
                        report_sent = "✓" if email_sent else "—"
                        st.metric(label="Report Dispatched", value=report_sent)
                    with m_col3:
                        st.metric(label="Distress Score ≥", value=f"{outreach_min_score}")

                # ── Final verdict ──
                if no_results or not email_sent:
                    st.warning(T["summary_no_report"])
                else:
                    st.success(T["summary_success"])

                # ── ROI & Value Dashboard ──
                if companies_found > 0:
                    st.divider()
                    render_roi_dashboard(
                        num_companies=companies_found,
                        ai_execution_time_seconds=_scan_elapsed,
                    )

                with st.expander(T["raw_logs_expander"]):
                    st.code(logs, language="text")
            else:
                status.update(state="error", label=T["status_error"])
                st.error(T["error_run"])
                with st.expander(T["raw_logs_expander"]):
                    st.code(logs, language="text")

        except Exception as e:
            st.error(T["error_start"].format(e=e))

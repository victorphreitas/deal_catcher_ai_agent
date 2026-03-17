import streamlit as st
import os
import subprocess
import re
from dotenv import load_dotenv, set_key

# Caminho para o seu arquivo .env
ENV_PATH = ".env"

# Carrega as variáveis atuais sem apagar nada
load_dotenv(ENV_PATH)

# ==========================================
# English-only UI strings (executive UX)
# ==========================================
T = {
    "title": "💼 Deal Catcher M&A",
    "intro": "Configure the search strategy and start scanning the market.",
    "tab1": "🎯 Market & Targets",
    "tab2": "🤖 Outreach Engine",
    "tab3": "📩 Executive Report",
    "tab1_subheader": "Search Criteria",
    "keywords_label": "Keywords (comma-separated):",
    "keywords_help": "Example: Tanklager, Mineralöltransporte, Energiehandel",
    "batch_label": "Search Volume (companies per run):",
    "batch_help": "Higher values consume more API credits and increase runtime.",
    "tab2_subheader": "AI Configuration",
    "gen_drafts_label": "Generate outreach draft emails?",
    "min_score_label": "Minimum crisis score to generate a draft:",
    "draft_lang_label": "Outreach draft language:",
    "draft_lang_de": "German (de)",
    "draft_lang_en": "English (en)",
    "tab3_subheader": "Report Delivery",
    "send_email_label": "Send email report when finished?",
    "email_to_label": "Recipient email:",
    "run_button": "🚀 Run Deal Catcher (Market Scan)",
    "settings_saved": "Settings saved. Starting engines...",
    "spinner": "Analyzing market and generating intelligence...",
    "success_done": "✅ Scan completed successfully! Report processed and sent (if enabled).",
    "error_run": "❌ Execution finished with errors.",
    "error_start": "Error starting process: {e}",
    "status_init": "🚀 Initializing Deal Catcher Agent...",
    "step1": "🔍 **Step 1/4:** Fetching target companies from OpenRegister API...",
    "step2": "🧮 **Step 2/4:** Calculating balance sheet Crisis Scores...",
    "step3": "🤖 **Step 3/4:** AI is writing personalized outreach drafts...",
    "step4": "📧 **Step 4/4:** Compiling Executive Report for email delivery...",
    "status_complete": "✅ Scan complete! Report delivered.",
    "status_error": "❌ Analysis encountered an issue.",
    "summary_success": "✅ **Mission Accomplished.** The market scan is complete, companies were scored, and the Executive Report has been sent to your inbox.",
    "summary_no_report": "⚠️ **Scan Complete, but no report sent.** The agent ran successfully, but no companies matched your strict criteria (e.g., Crisis Score was too low, or Net Income exceeded limits). Try broadening your keywords or lowering the minimum score.",
    "raw_logs_expander": "⚙️ View Raw Developer Logs",
}

# ==========================================
# Configuração da Página UI
# ==========================================
st.set_page_config(
    page_title="Deal Catcher | M&A Intelligence",
    page_icon="💼",
    layout="centered",
    initial_sidebar_state="collapsed"
)

st.title(T["title"])
st.markdown(T["intro"])
st.divider()

# ==========================================
# Componentes da Interface (Lendo do .env atual)
# ==========================================
tab1, tab2, tab3 = st.tabs([T["tab1"], T["tab2"], T["tab3"]])

with tab1:
    st.subheader(T["tab1_subheader"])
    # Keywords
    current_keywords = os.getenv("TARGET_KEYWORDS", "")
    target_keywords = st.text_input(T["keywords_label"], value=current_keywords, help=T["keywords_help"])
    
    # Batch Size
    current_batch = int(os.getenv("SEARCH_BATCH_SIZE", "10"))
    search_batch_size = st.slider(T["batch_label"], min_value=5, max_value=30, value=current_batch, help=T["batch_help"])

    # Max Net Income (EUR)
    current_max_income = int(os.getenv("MAX_NET_INCOME_EUR", "1000000"))
    max_net_income_eur = st.number_input(
        "Maximum Net Income (EUR)",
        min_value=0,
        max_value=10_000_000,
        step=100_000,
        value=current_max_income,
        help="Maximum allowed net income for a company to be considered a distressed target.",
    )
    st.caption(f"Selected threshold: € {int(max_net_income_eur):,}")

with tab2:
    st.subheader(T["tab2_subheader"])
    # Ativar Drafts
    current_gen_drafts = os.getenv("GENERATE_OUTREACH_DRAFTS", "true").lower() == "true"
    gen_drafts = st.toggle(T["gen_drafts_label"], value=current_gen_drafts)
    
    # Score Mínimo para Draft
    current_min_score = int(os.getenv("OUTREACH_MIN_SCORE", "50"))
    outreach_min_score = st.slider(T["min_score_label"], min_value=0, max_value=100, value=current_min_score)
    
    # Idioma
    current_lang = os.getenv("OUTREACH_DRAFT_LANGUAGE", "de")
    lang_index = 0 if current_lang == "de" else 1
    draft_lang = st.selectbox(
        T["draft_lang_label"],
        options=["de", "en"],
        index=lang_index,
        format_func=lambda x: T["draft_lang_de"] if x == "de" else T["draft_lang_en"],
    )

with tab3:
    st.subheader(T["tab3_subheader"])
    # Ativar Email
    current_send_email = os.getenv("SEND_EMAIL", "true").lower() == "true"
    send_email = st.toggle(T["send_email_label"], value=current_send_email)
    
    # Destinatário
    current_email_to = os.getenv("EMAIL_TO", "")
    email_to = st.text_input(T["email_to_label"], value=current_email_to)

st.divider()

# ==========================================
# Lógica de Execução
# ==========================================
if st.button(T["run_button"], use_container_width=True, type="primary"):
    
    # 1. Atualizar o arquivo .env cirurgicamente (sem tocar nas senhas)
    set_key(ENV_PATH, "TARGET_KEYWORDS", target_keywords)
    set_key(ENV_PATH, "SEARCH_BATCH_SIZE", str(search_batch_size))
    set_key(ENV_PATH, "MAX_NET_INCOME_EUR", str(max_net_income_eur))
    set_key(ENV_PATH, "GENERATE_OUTREACH_DRAFTS", "true" if gen_drafts else "false")
    set_key(ENV_PATH, "OUTREACH_MIN_SCORE", str(outreach_min_score))
    set_key(ENV_PATH, "OUTREACH_DRAFT_LANGUAGE", draft_lang)
    set_key(ENV_PATH, "SEND_EMAIL", "true" if send_email else "false")
    set_key(ENV_PATH, "EMAIL_TO", email_to)
    
    st.success(T["settings_saved"])
    
    # 3. Executar o main.py em background e capturar os prints
    with st.spinner(T["spinner"]):
        try:
            # Roda o código e captura stdout/stderr em tempo real
            process = subprocess.Popen(
                ["python", "main.py"], 
                stdout=subprocess.PIPE, 
                stderr=subprocess.STDOUT, 
                text=True,
                bufsize=1,
                universal_newlines=True
            )
            
            # Smart Translator: AI-like progress + outcome extraction (no raw lines printed)
            logs = ""
            companies_found = 0
            email_sent = False
            no_results = False
            current_step = 0

            with st.status(T["status_init"], expanded=True) as status:
                progress_text = st.empty()
                progress_text.markdown(T["step1"])

                for line in process.stdout:
                    logs += line
                    low = (line or "").lower()

                    # Step translation (no raw output)
                    if (("search" in low) or ("openregister" in low)) and current_step < 1:
                        current_step = 1
                        progress_text.markdown(T["step1"])
                    elif (("score" in low) or ("calculat" in low) or ("balance sheet" in low)) and current_step < 2:
                        current_step = 2
                        progress_text.markdown(T["step2"])
                    elif (("draft" in low) or ("llm" in low) or ("qwen" in low) or ("gemini" in low)) and current_step < 3:
                        current_step = 3
                        progress_text.markdown(T["step3"])
                    elif (("email" in low) or ("smtp" in low) or ("send" in low)) and current_step < 4:
                        current_step = 4
                        progress_text.markdown(T["step4"])

                    # Outcome tracking
                    if ("no results" in low) or ("no companies" in low) or ("0 companies" in low) or ("0 company" in low):
                        no_results = True
                    if ("email was not sent" in low) or ("was not sent" in low):
                        email_sent = False
                    if ("executive report sent successfully" in low) or ("report sent successfully" in low) or ("email sent successfully" in low):
                        email_sent = True
                    if ("email send failed" in low) or ("email was not sent" in low):
                        email_sent = False

                    # Try to extract number of companies processed/loaded
                    m = re.search(r"→\s*(\d+)\s+companies\s+loaded", line)
                    if m:
                        try:
                            companies_found = int(m.group(1))
                        except ValueError:
                            pass
                
            process.wait()
            
            if process.returncode == 0:
                status.update(state="complete", label=T["status_complete"])
                # Final executive summary (outside status)
                if no_results or not email_sent:
                    st.warning(T["summary_no_report"])
                else:
                    st.success(T["summary_success"])
                with st.expander(T["raw_logs_expander"]):
                    st.code(logs, language="text")
            else:
                status.update(state="error", label=T["status_error"])
                st.error(T["error_run"])
                with st.expander(T["raw_logs_expander"]):
                    st.code(logs, language="text")
                
        except Exception as e:
            st.error(T["error_start"].format(e=e))
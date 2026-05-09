# Architecture — Deal Catcher AI Agent
> Last audited: 2026-05-01 · branch: brain-v1

This document is a **true reflection of the system as it exists in code**. No features are assumed or invented.

---

## 1. System Overview

Deal Catcher is an AI-powered **Distressed M&A intelligence platform** targeting German SMEs (Mittelstand). Its purpose is to identify companies in financial distress that are potential acquisition targets by scanning the German commercial register via OpenRegister API, scoring them algorithmically, drafting personalized outreach emails, and delivering a structured executive report by email.

**Tech stack:** Python 3.11 · Streamlit · SQLite · LangChain · Google Gemini · OpenAI · Resend · Docker

**Deployment:** Docker container exposed on port 8501, proxied through Nginx at `agent.dealcatcherai.com` (DigitalOcean droplet).

---

## 2. Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│  Browser (HTTPS)                                                    │
│       ↓                                                             │
│  Nginx :80/:443  →  proxy_pass  →  Streamlit :8501                 │
└─────────────────────────────────────────────────────────────────────┘
                               │
                    ┌──────────▼──────────┐
                    │      app.py         │   ← Primary UI entrypoint
                    │  (Streamlit)        │
                    └──────────┬──────────┘
                               │
              ┌────────────────▼──────────────────┐
              │         auth_gate.py               │
              │  Cookie check → SQLite session     │
              └────────────────┬──────────────────┘
                               │ authenticated
              ┌────────────────▼──────────────────┐
              │   Streamlit UI (4 tabs)            │
              │   Tab1: Search criteria             │
              │   Tab2: Outreach engine             │
              │   Tab3: Report delivery             │
              │   Tab4: Infrastructure (admin only) │
              └────────────────┬──────────────────┘
                               │ "Launch Market Scan"
                               │ writes .env  →  spawns subprocess
                    ┌──────────▼──────────┐
                    │       main.py        │   ← Backend pipeline
                    └──────────┬──────────┘
                               │
          ┌────────────────────┼────────────────────┐
          ↓                    ↓                     ↓
  OpenRegister API     src/calculator.py     src/llm_brain.py
  (POST search +       (Crisis Score 0-100,  (ReportGenerator cascade:
   GET /company/{id})   deterministic)        Qwen → Gemini → OpenAI → mock)
          ↓                    ↓                     ↓
  cache_empresas.json   CompanyFinancialSummary   LLMScoreResult
                         (narrative for LLM)      (report + outreach draft)
                                                        ↓
                                              src/email_service.py
                                              (Resend REST API → HTML email)
```

---

## 3. Component Breakdown

| Component | File(s) | Purpose | Technology |
|---|---|---|---|
| **UI entrypoint** | `app.py` | Streamlit web interface; configuration tabs; spawns `main.py` as subprocess | Streamlit |
| **Backend pipeline** | `main.py` | Full scan: search → fetch → score → LLM → email | Python subprocess |
| **Auth gate** | `auth_gate.py` | Auth UI (sign-in/sign-up/reset) and session check before any UI renders | Streamlit, streamlit-cookies-controller |
| **Auth database** | `src/auth_db.py` | SQLite schema: `users`, `sessions`, `reset_tokens` | SQLAlchemy Core, SQLite WAL |
| **Auth service** | `src/auth_service.py` | sign_up, sign_in, sign_out, session verify, password reset; whitelist enforced on sign_up | bcrypt (12 rounds), secrets.token_urlsafe |
| **Data models** | `src/models.py` | `YearlyFinancials` (HGB balance sheet per year) · `CompanyRaw` (company + multi-year financials + contact info) · `load_mock_companies()` | Pydantic v2 |
| **API client (production)** | `src/api_client.py` | OpenRegister REST client with local cache; writes api_meta.json + credit_ledger.json | requests, JSON cache |
| **API client (legacy)** | `src/openregister_client.py` | Alternative client using `openregister` SDK; used in some validator scripts | `openregister` SDK (not in requirements.txt) |
| **Legacy API wrapper** | `src/openregister_api.py` | Thin requests wrapper used by `CrisisPipeline` (legacy CLI only) | requests |
| **Calculator** | `src/calculator.py` | 5-block deterministic Crisis Score (0-100); builds LLM narrative | Pure Python, Pydantic |
| **LLM brain** | `src/llm_brain.py` | Cascading LLM router; generates executive report + outreach draft | LangChain, Gemini, OpenAI, HuggingFace |
| **Email service** | `src/email_service.py` | HTML executive report builder; outreach mailto link; Google search fallback link | Resend SDK |
| **API metadata** | `src/api_meta.py` | Read-only reader for `data/api_meta.json` and `data/credit_ledger.json` | JSON |
| **Cache manager** | `src/cache_manager.py` | JSON cache for `processed_companies.json` (legacy pipeline only; not used in production) | JSON |
| **ROI dashboard** | `roi_dashboard.py` | Renders post-scan KPI cards: targets screened, execution time, analyst hours displaced | Streamlit (HTML/CSS) |
| **Legacy crisis agent** | `src/crisis_agent.py` | **MOCK/PLACEHOLDER** — random scores seeded by company_id hash; only called by legacy scripts | Python `random` |
| **Legacy pipeline** | `src/crisis_pipeline.py` | Orchestrates legacy CLI path: search → cache → crisis_agent; not called by main.py | CrisisPipeline class |
| **UI sandbox** | `test_ui_sandbox.py` | Standalone Streamlit page for ROI dashboard design iteration; reads mock_data.json | Streamlit |

---

## 4. Data Flow

### 4.1 Full production flow (triggered by "Launch Market Scan")

```
1. USER submits config via Streamlit UI
   └─ Target keywords (comma-separated)
   └─ Batch size (5–30 companies)
   └─ Max net income threshold (EUR)
   └─ Outreach: enabled/disabled, min score, language (de/en)
   └─ Email: enabled/disabled, recipient address

2. app.py writes config to .env (safe_set_key, no atomic rename — Docker bind-mount safe)

3. app.py spawns: subprocess.Popen(["python", "main.py"])
   └─ stdout is streamed line-by-line; app.py parses for step markers, company count, email outcome

4. main.py — STEP 1: Search
   └─ reads search_state.json → last_page_processed → current_page = last + 1
   └─ OpenRegisterClient.search_target_companies(page, per_page)
      └─ POST https://api.openregister.de/v1/search/company
         Body: { filters: [net_income ≤ MAX_NET_INCOME_EUR*100 (cents), active=true],
                           pagination: {page, per_page},
                           query: {value: keyword} (one call per keyword if keywords set) }
      └─ Response: list of {id, name, ...} company stubs
      └─ _write_api_meta() → data/api_meta.json (headers, status, timestamp)
      └─ _track_credits("POST /v1/search/company") → data/credit_ledger.json (+1 credit per call)
   └─ if 0 results → reset search_state.json to page 0 → exit
   └─ saves current_page to search_state.json

5. main.py — STEP 2: Fetch financials per company
   └─ For each company_id from search results:
      a. Check cache_empresas.json (keyed by company_id)
         → CACHE HIT: return raw dict; skip API call
         → CACHE MISS: GET https://api.openregister.de/v1/company/{company_id}
            └─ _write_api_meta() → data/api_meta.json
            └─ _track_credits("GET /v1/company/{id}") → data/credit_ledger.json (+10 credits)
            └─ save response to cache_empresas.json
      b. map_api_response_to_company_raw(company_id, api_response)
         └─ Extract: name (from name.name), industry (WZ2025 code or purpose text, ≤200 chars)
         └─ _indicators_to_financials(indicators):
            - Convert values from cents (API) → EUR (÷100)
            - Map: balance_sheet_total→Bilanzsumme, equity→Eigenkapital,
                   liabilities→Verbindlichkeiten, cash→Kassenbestand,
                   pension_provisions→Rueckstellungen, materials→Vorraete,
                   net_income→net_income (EUR), short_term_liabilities→Kurzfristige_Verbindlichkeiten,
                   receivables→Forderungen_LuL, trade_payables→Verbindlichkeiten_LuL,
                   intangibles→Immaterielle_Vermoegensgegenstaende,
                   current_assets→Umlaufvermoegen,
                   other_assets→Sonstige_Vermoegensgegenstaende,
                   accruals→Rechnungsabgrenzungsposten
            - HEURISTIC: if short_term_liabilities absent → KV = liabilities * 0.5
            - HEURISTIC: if current_assets absent → Umlauf = max(cash+inventory+receivables, bilanz*0.4)
         └─ Extract contact: address.formatted_value, representation (DIRECTOR/OWNER roles),
            contact.email, contact.website_url, contact.social_media.linkedin
         └─ Returns CompanyRaw (Pydantic)
         └─ Returns None if no financial indicators → company skipped

6. main.py — STEP 3: Crisis Score (deterministic)
   └─ compute_summary(CompanyRaw) → CompanyFinancialSummary
      └─ calculate_crisis_score(financials_history):

         BLOCK 1 — Solvency/Equity (max 45 pts):
           equity_ratio = Eigenkapital / Bilanzsumme * 100
           if equity_ratio ≤ 0:  +35
           elif equity_ratio ≤ 10: +25
           elif equity_ratio ≤ 20: +15
           if equity eroded 2 consecutive years: +10
           if debt_to_assets ≥ 0.95: +5 | ≥ 0.90: +3
           → cap at 45

         BLOCK 2 — Liquidity (max 30 pts):
           current_ratio = Umlaufvermoegen / KV
           if current_ratio < 1.0: +15
           NWC = Umlaufvermoegen - KV
           if NWC < 0: +10
           quick_ratio = (Umlauf - Vorraete) / KV
           if quick_ratio < 0.8: +10
           if Kassenbestand is not None:
             cash_ratio = Kassenbestand / KV
             if cash_ratio < 0.2: +5
           → cap at 30

         BLOCK 3 — Refinancing/Maturity Risk (max 20 pts):
           if share of short-term in total debt > 50% and rising vs prev year: +10
           if KV rising for 2+ consecutive years: +10
           → cap at 20

         BLOCK 4 — Working Capital Red Flags (max 10 pts):
           YoY growth > 25% in Forderungen_LuL: +5
           YoY growth > 25% in Vorraete: +5
           YoY growth > 25% in Verbindlichkeiten_LuL: +5
           → cap at 10

         BLOCK 5 — Balance Sheet Quality (max 5 pts):
           if intangibles/Bilanzsumme > 20% and equity_ratio < 20%: +3
           if Sonstige_Vermoegen or accruals grew > 25% YoY: +2 each
           → cap at 5

         AUTO-ESCALATION:
           if equity ≤ 0 and (current_ratio < 1 OR NWC < 0): score = max(score, 70)
           if equity ≤ 0 and KV = 0: score = max(score, 70)

         CATEGORIES: 0-29=Stable · 30-49=Strained · 50-69=At Risk · 70-100=Acute Crisis

      └─ Builds metrics_text (key ratios for last year)
      └─ Builds history_table (tabular history per year: 8 columns)
      └─ Builds ratio_overview (last 3 years: Equity%, D/A, Current, Quick, NWC, Cash, Share_ST)
      └─ Builds data_gaps_note (missing Kassenbestand years, zero Forderungen/Verbindlichkeiten_LuL)
      └─ Builds narrative (concatenation of all above — input to LLM)

7. main.py — STEP 4: LLM Executive Report
   └─ _build_llm_chain() → ReportGenerator (initialized once for entire run)
      └─ Optionally creates Qwen chain if USE_OPEN_SOURCE_LLM=true
      └─ Creates Gemini chain: ChatGoogleGenerativeAI(model="gemini-2.5-flash", temp=0.2)
         with structured output → ExecutiveReport (Pydantic)
      └─ Creates OpenAI chain: ChatOpenAI(model="gpt-4o-mini", temp=0.2)
         with structured output → ExecutiveReport (Pydantic)

   └─ For each CompanyFinancialSummary:
      a. ReportGenerator.generate_report(crisis_score, crisis_category, narrative)
         Cascade: (Qwen →) Gemini → OpenAI → mock fallback
         System prompt: German financial analyst (Distressed M&A), score pre-calculated
         User prompt: includes narrative with metrics/ratios/tables
         Output fields: executive_summary · top_warning_signals (≤5) ·
                        diagnosis_solvency · diagnosis_liquidity · diagnosis_refinancing ·
                        diagnosis_working_capital · diagnosis_balance_sheet_quality ·
                        data_gaps · next_review_steps
         ALL output text must be in professional German (Geschäftsdeutsch)

      b. (if GENERATE_OUTREACH_DRAFTS=true AND score ≥ OUTREACH_MIN_SCORE AND draft_count < MAX_OUTREACH_DRAFTS):
         ReportGenerator.generate_outreach_draft(company_name, management_names, is_profit_hidden, language, ...)
         Cascade: Gemini → OpenAI → None
         System prompt: Senior PE Associate, Frankfurt, M&A focus, anti-AI-tone rules
         Output: 4-paragraph cold email body (no subject line)
         If is_profit_hidden=true: email acknowledges protected financials without revealing analysis

      c. LLMScoreResult assembled:
         score/category from Python, report from LLM, outreach_draft attached if generated
         contact info (address, management names, email, website, LinkedIn) carried through

8. main.py — Ranking
   └─ Sort results by score descending (Acute Crisis first)
   └─ Print structured output per company to stdout:
      Name · Score · Category · Net Income · Provider · Executive Summary ·
      Warning Signals · Ratio Overview · 5-part Diagnosis · Gaps · Next Steps

9. main.py — Email delivery
   └─ Filter: score ≥ 30 AND (net_income is None OR net_income ≤ MAX_NET_INCOME_EUR)
   └─ If no filtered results → print warning, no email sent
   └─ send_executive_report(filtered_results, recipient):
      └─ Build HTML: header → summary table (Company | ID | Score | Category | Net Income)
                     → detail blocks per company (summary, warning signals,
                        contact/management section, mailto:?outreach link if draft exists,
                        Google search fallback if no email/website,
                        analyst note for protected financials)
      └─ resend.Emails.send({from, to, subject, html}) via Resend REST API
      └─ Print "Email sent" or "Email send failed" (parsed by app.py)

10. app.py — Post-scan UI update
    └─ st.status updated to COMPLETE or ERROR
    └─ Metrics: companies scanned · report dispatched (✓/—) · min score threshold
    └─ ROI dashboard rendered (render_roi_dashboard(num_companies, elapsed_seconds))
    └─ Raw developer logs expander
```

### 4.2 Authentication flow

```
Browser loads app.py
  ↓ auth_gate.require_auth()
  ├── Check ?reset_token= query param → render reset form if present
  ├── Check st.session_state["authenticated"] → True: skip to app
  ├── Check cookie "dc_session_token"
  │     → auth.verify_session(token) → users/sessions tables
  │     → valid: set session_state, return True
  └── None of above → render auth tabs:
        Sign In: sign_in(email, pw) → verify bcrypt → create session → set cookie (10yr)
        Create Account:
          → whitelist check (data/whitelist.json); blocks if email not in list
          → sign_up(email, pw) → insert user → create session → send welcome email (Resend)
        Forgot Password:
          → request_password_reset(email)
          → insert reset_token (15min TTL) → send reset link email (Resend)
          → link format: {APP_BASE_URL}/?reset_token={token}
        Reset Password (from ?reset_token= link):
          → complete_password_reset(token, new_pw)
          → validate token not expired/used → update password_hash → mark token used
          → revoke all existing sessions for email
```

---

## 5. Feature Inventory

| Feature | File(s) | Status | Notes |
|---|---|---|---|
| Streamlit web UI (dark theme) | `app.py` | **Fully implemented** | Premium dark mode CSS; EN/DE i18n |
| Auth gate (sign-in / sign-up) | `auth_gate.py`, `src/auth_service.py` | **Fully implemented** | bcrypt, persistent cookies |
| Whitelist-gated registration | `src/auth_service.py`, `data/whitelist.json` | **Fully implemented** | Admin manages via Tab 4 |
| Password reset via email | `src/auth_service.py` | **Fully implemented** | 15-min token, Resend delivery |
| OpenRegister company search | `src/api_client.py` | **Fully implemented** | POST /v1/search/company; keyword filter; net_income + active filters |
| Paginated search state | `main.py`, `search_state.json` | **Fully implemented** | Advances one page per run; resets on empty result |
| Company financial detail fetch | `src/api_client.py` | **Fully implemented** | GET /v1/company/{id}; local JSON cache |
| API response cache | `cache_empresas.json` | **Fully implemented** | Per company_id; no expiry |
| Field mapping (cents → EUR) | `src/api_client.py` | **Fully implemented** | All financial values from API in cents; converted on ingest |
| Contact/management extraction | `src/api_client.py`, `src/models.py` | **Fully implemented** | address, DIRECTOR/OWNER names, email, website, LinkedIn |
| 5-block Crisis Score algorithm | `src/calculator.py` | **Fully implemented** | Balance sheet only; deterministic; 0-100; auto-escalation rule |
| LLM executive report (German) | `src/llm_brain.py` | **Fully implemented** | Gemini 2.5 Flash primary; 7-field structured output |
| Cascading LLM fallback | `src/llm_brain.py` | **Fully implemented** | Qwen (opt-in) → Gemini → OpenAI → mock |
| Outreach email draft generation | `src/llm_brain.py` | **Fully implemented** | Gemini/OpenAI; de/en; score-gated; protected-profit handling |
| Outreach mailto: link in email | `src/email_service.py` | **Fully implemented** | Pre-filled subject + body; RFC-compliant URL encoding |
| Executive HTML email | `src/email_service.py` | **Fully implemented** | Resend API; table + detail blocks; score-badge colors; contact section |
| Google search fallback link | `src/email_service.py` | **Fully implemented** | Shown in email when no email/website available |
| Analyst note for hidden profits | `src/email_service.py`, `main.py` | **Fully implemented** | Detects null net_income; flags in email + console |
| ROI dashboard (post-scan) | `roi_dashboard.py` | **Fully implemented** | KPI cards: targets / execution time / analyst hours condensed |
| Infrastructure tab (admin) | `app.py`, `src/api_meta.py` | **Fully implemented** | Rate limit cards, credit ledger, whitelist editor, raw headers |
| Credit ledger (local tracking) | `src/api_client.py`, `src/api_meta.py` | **Fully implemented** | Manual offset + auto-tracked per endpoint; displayed in Tab 4 |
| Config persistence to .env | `app.py` | **Fully implemented** | safe_set_key() — Docker bind-mount safe |
| i18n (EN/DE) | `app.py` | **Fully implemented** | All UI strings; 2-language pill toggle |
| Docker deployment | `Dockerfile`, `docker-compose.yml` | **Fully implemented** | Python 3.11-slim; Nginx proxy; volumes for data/, .env, auth.db |
| Streamlit theme config | `.streamlit/config.toml` | **Fully implemented** | Dark base; blue primary color |
| ROI dashboard sandbox | `test_ui_sandbox.py` | **Implemented (dev tool)** | Reads mock_data.json; not part of production flow |
| Legacy CrisisPipeline CLI | `scripts/run_crisis_pipeline.py` | **Superseded / mock** | Uses crisis_agent.py (random scores); not production |
| validate_flow.py script | `scripts/validate_flow.py` | **Broken** | Imports `src.data_loader` which does not exist in codebase |
| CacheManager | `src/cache_manager.py` | **Implemented, unused in production** | Used only by legacy CrisisPipeline |

---

## 6. External Integrations

| Service | Purpose | Endpoint / SDK | Auth | Env Var |
|---|---|---|---|---|
| **OpenRegister API** | German company search + financial data | `POST https://api.openregister.de/v1/search/company` `GET https://api.openregister.de/v1/company/{id}` | Bearer token | `OPENREGISTER_API_KEY` |
| **Google Gemini** | Primary LLM — executive reports + outreach drafts | `langchain_google_genai.ChatGoogleGenerativeAI` model `gemini-2.5-flash` | API key | `GOOGLE_API_KEY` |
| **OpenAI** | Fallback LLM — executive reports + outreach drafts | `langchain_openai.ChatOpenAI` model `gpt-4o-mini` | API key | `OPENAI_API_KEY` |
| **HuggingFace** | Optional open-source LLM (Qwen) — feature-flagged | `ChatHuggingFace.from_model_id("Qwen/Qwen2.5-7B-Instruct")` via HF Inference endpoint | Hub token | `HUGGING_FACE_HUB_TOKEN` · `USE_OPEN_SOURCE_LLM=true` |
| **Resend** | Transactional email — executive reports + auth emails | `resend.Emails.send()` REST API | API key | `RESEND_API_KEY` · `EMAIL_FROM` |

---

## 7. Mock vs Real Data

### Real (live) in production

| Component | Status |
|---|---|
| OpenRegister API calls | Real — live HTTP requests with real API key |
| Company financial data | Real — balance sheet indicators from OpenRegister |
| `cache_empresas.json` | Real cached API responses (persists across restarts via Docker volume) |
| Gemini 2.5 Flash executive reports | Real — structured output via langchain-google-genai |
| GPT-4o-mini executive reports (fallback) | Real — structured output via langchain-openai |
| Resend email delivery | Real — REST API with verified sender domain |
| SQLite auth database (`data/auth.db`) | Real — bcrypt hashes, persistent sessions |
| Crisis Score algorithm | Real deterministic calculation — no randomness |

### Mock / Placeholder / Not used in production path

| Component | Status | Evidence |
|---|---|---|
| `mock_data.json` | Test dataset only | Contains 5+ synthetic German companies (IDs like `DE_EXC_001`); never loaded by `main.py` |
| `src/crisis_agent.py` → `analyze_crisis()` | **Random placeholder** | Uses `random.Random(seed)` seeded by hash of company_id; comment says "Platzhalter" |
| `src/crisis_pipeline.py` → `CrisisPipeline` | Superseded | Only called from `scripts/run_crisis_pipeline.py`; uses `crisis_agent.py` |
| `processed_companies.json` | Legacy cache | Written by `CrisisPipeline` only; `main.py` does not use it |
| `cumulative_companies=450` / `cumulative_hours_saved=450` | Hardcoded defaults | `roi_dashboard.py` line 91–92; not dynamically tracked across runs |
| Qwen route (`USE_OPEN_SOURCE_LLM`) | Real but opt-in | Off by default; uses HF cloud endpoint, no local GPU needed |

### Fallback / estimation logic in production

| Situation | Fallback Behavior |
|---|---|
| `short_term_liabilities` absent from API | `KV = total_liabilities * 0.5` (heuristic in `api_client.py:211`) |
| `current_assets` absent or zero from API | `Umlauf = max(cash+inventory+receivables, bilanz*0.4)` (heuristic) |
| `Kassenbestand` is null | Cash Ratio not calculated; noted in data_gaps |
| Gemini fails | Retry with OpenAI gpt-4o-mini |
| OpenAI fails | Return `_mock_report("Fehler in der API")` with N/A in all fields |
| `net_income` is null/zero in API | `is_profit_hidden=True`; email shows "GEHEIM / GESCHÜTZT"; outreach email handles gracefully |
| OpenRegister returns 0 results for page | `search_state.json` resets to 0; next run starts at page 1 |
| Credit ledger exhausted | Run button disabled in UI; hardcoded UI block |

---

## 8. Output Structure

### 8.1 Console output (`main.py` → stdout, streamed to `app.py`)

```
Initializing OpenRegister client and cache...
  → Client and cache ready.

Starting search: Page {n} (Batch Size: {n})
  → {n} search result(s).

  [1] {company_name} ({id}) [CACHE|API]
  → {n} companies loaded (with valid balance sheet).

Computing Crisis Score (0-100)...
  → Summaries and scores computed.

Initializing LLM...
  [1/{n}] {name} (Score {s} — {category})...
  DEBUG Outreach: ...

FINAL RANKING — Crisis Score + Executive Report
================================================================
  #1  {company_name} ({company_id})
      Score: {s}/100 — {category}
      💰 Net Income (last year): € {value} | [PROTECTED]
      Provider: gemini|openai|qwen|mock
      Summary: {executive_summary}
      Warning signals: [up to 5 bullet points]
      Ratio Overview (t, t-1, t-2): [table]
      Diagnosis: Solvency/Liquidity/Refinancing/Working capital/Balance sheet quality
      Gaps: {data_gaps}
      Next steps: {next_review_steps}

📧 Executive report sent successfully to {email}
```

### 8.2 HTML email (via Resend)

Structure:
- **Header**: "M&A Alert: Distressed Assets — Krisenerkennung Report"
- **Overview table**: Company | ID | Krisen-Score (color-coded badge) | Category (DE) | Net Income
- **Detail blocks** per company:
  - Company name (h3)
  - Net Income highlight (GEHEIM if hidden)
  - Analyst note if hidden (link to unternehmensregister.de)
  - Executive summary
  - Top warning signals (ul)
  - Contact & Management section: Geschäftsführung names, address, email, website, LinkedIn
  - "Kontakte bei Google recherchieren" button if no direct contact info
  - "📧 Outreach-Entwurf öffnen" mailto: button if outreach draft generated
- **Footer**: "Automatisch generiert durch Deal Catcher AI Agent. Vertraulich."

Score badge colors: Acute Crisis=`#dc3545` · At Risk=`#fd7e14` · Strained=`#ffc107` · Stable=`#28a745`

### 8.3 Streamlit post-scan UI

- `st.metric`: Companies Scanned · Report Dispatched (✓/—) · Distress Score ≥ N
- ROI dashboard: 3-column KPI grid (targets screened, pipeline execution time, analyst hours condensed) + 2-column all-time totals + operational memo
- Raw developer logs (collapsible)

---

## 9. Known Limitations

The following limitations are based **exclusively on evidence in the code**:

| # | Limitation | Location | Evidence |
|---|---|---|---|
| 1 | **`scripts/validate_flow.py` is broken** | `scripts/validate_flow.py:26` | Imports `from src.data_loader import load_companies`; `src/data_loader.py` does not exist in the codebase |
| 2 | **`openregister` SDK not in requirements.txt** | `requirements.txt`, `src/openregister_client.py:125` | `from openregister import Openregister` in openregister_client.py; package not listed; will fail if module is called in production |
| 3 | **One API page per scan run** | `main.py:87` | `current_page = _get_last_page() + 1`; only one page fetched; pagination spans multiple runs via search_state.json |
| 4 | **KV estimated as 50% of liabilities** | `src/api_client.py:212` | When `short_term_liabilities` not in API response: `kv = verbindlichkeiten * 0.5`. Affects Blocks 2, 3, 4 of Crisis Score |
| 5 | **Umlaufvermoegen estimated from heuristic** | `src/api_client.py:222–228` | When `current_assets` absent or ≤ 0: `max(cash+inventory+receivables, bilanz*0.4)` |
| 6 | **OpenRegister returns no credit/rate-limit headers** | `data/api_meta.json` | All `rate_limit_*` and `credits_*` fields are `null` in actual API responses; credit tracking is entirely local (manual_offset + tracked_used) |
| 7 | **`cache_empresas.json` never expires** | `src/api_client.py:365–483` | No TTL or invalidation logic; cached financial data may be stale |
| 8 | **Cumulative ROI stats are hardcoded** | `roi_dashboard.py:91` | `cumulative_companies=450, cumulative_hours_saved=450` are defaults, not computed from actual history |
| 9 | **`src/crisis_agent.py` is a random placeholder** | `src/crisis_agent.py:50–57` | Score = `random.Random(seed).randint(15, 85)`. Only used by legacy CLI scripts, not the production pipeline |
| 10 | **`CacheManager` / `processed_companies.json` unused in production** | `src/cache_manager.py` | No calls from `main.py` or `app.py`; written only by `CrisisPipeline` (legacy script path) |
| 11 | **Outreach drafts not persisted between runs** | `main.py`, `src/llm_brain.py` | Drafts exist only in memory during a run; embedded in the email HTML but not saved to disk |
| 12 | **`search_state.json` deduplication** | `main.py:31–47` | Only tracks page number; no deduplication across pages (same company may appear on multiple pages if API returns overlapping results) |
| 13 | **`architecture.md` (lowercase) exists alongside `ARCHITECTURE.md`** | repo root | Two architecture files at root; `architecture.md` has unknown/separate content |
| 14 | **No retry logic on API timeout** | `src/api_client.py:407,469` | `timeout=30`; no retry on network errors; exception propagates to `main.py` |
| 15 | **`Forderungen_LuL` and `Verbindlichkeiten_LuL` often zero** | `src/calculator.py:283` | `data_gaps_note` logs this when all years show zero; Block 4 cannot fire for these companies |

---

## 10. Environment Variables Reference

| Variable | Default | Description |
|---|---|---|
| `ADMIN_EMAIL` | `victorphreitas@gmail.com` | Email with access to Infrastructure tab (Tab 4) |
| `OPENREGISTER_API_KEY` | — | Bearer token for OpenRegister API (required) |
| `GOOGLE_API_KEY` | — | Google Gemini API key (primary LLM) |
| `OPENAI_API_KEY` | — | OpenAI API key (fallback LLM) |
| `HUGGING_FACE_HUB_TOKEN` | — | HuggingFace token for Qwen inference endpoint |
| `USE_OPEN_SOURCE_LLM` | `false` | Enable Qwen as first LLM in cascade |
| `TARGET_KEYWORDS` | `` (empty) | Comma-separated German keywords; empty = all sectors |
| `SEARCH_BATCH_SIZE` | `10` | Companies per search page (5–30 in UI) |
| `MAX_NET_INCOME_EUR` | `1000000` | Upper net income bound for distressed filter |
| `GENERATE_OUTREACH_DRAFTS` | `false` | Enable cold email draft generation |
| `OUTREACH_MIN_SCORE` | `50` | Minimum Crisis Score to generate a draft |
| `MAX_OUTREACH_DRAFTS` | `70` | Cap on drafts per run |
| `OUTREACH_DRAFT_LANGUAGE` | `de` | Language for drafts: `de` or `en` |
| `SEND_EMAIL` | `false` | Send executive report by email after scan |
| `EMAIL_TO` | — | Report recipient address |
| `RESEND_API_KEY` | — | Resend API key for email delivery |
| `EMAIL_FROM` | — | Verified sender address in Resend account |
| `APP_BASE_URL` | `https://agent.dealcatcherai.com` | Base URL for password-reset deep links |

---

## 11. File & Storage Layout

```
/
├── app.py                    ← Streamlit UI entrypoint (run this)
├── main.py                   ← Backend pipeline (spawned by app.py)
├── auth_gate.py              ← Auth UI + session logic
├── roi_dashboard.py          ← Post-scan ROI KPI component
├── test_ui_sandbox.py        ← Dev sandbox for ROI dashboard design
├── mock_data.json            ← Test dataset (10 synthetic German companies)
├── search_state.json         ← Pagination state {last_page_processed: N}
├── cache_empresas.json       ← Raw API cache {company_id: api_response_dict}
├── processed_companies.json  ← Legacy CrisisPipeline cache (unused in production)
├── .env                      ← All secrets and runtime config
├── .env.example              ← Template (committed; no secrets)
├── requirements.txt          ← Production dependencies (no torch/transformers)
├── requirements-local.txt    ← Local dev deps (torch, transformers, etc.)
├── Dockerfile                ← Python 3.11-slim; EXPOSE 8501; runs app.py
├── docker-compose.yml        ← Service config; volumes: data/, .env, auth.db
│
├── src/
│   ├── models.py             ← Pydantic models (YearlyFinancials, CompanyRaw)
│   ├── calculator.py         ← Crisis Score engine + CompanyFinancialSummary
│   ├── llm_brain.py          ← ReportGenerator (LLM cascade) + LLMScoreResult
│   ├── api_client.py         ← OpenRegisterClient (production REST client + cache)
│   ├── email_service.py      ← HTML email builder + Resend dispatch
│   ├── auth_db.py            ← SQLAlchemy schema (users/sessions/reset_tokens)
│   ├── auth_service.py       ← AuthService (all auth operations + email)
│   ├── api_meta.py           ← Reader for data/api_meta.json + credit_ledger.json
│   ├── cache_manager.py      ← CacheManager (legacy; used by crisis_pipeline only)
│   ├── openregister_client.py← Alternative client (openregister SDK; legacy)
│   ├── openregister_api.py   ← Thin requests wrapper (legacy; used by CrisisPipeline)
│   ├── crisis_agent.py       ← MOCK placeholder (random scores; legacy scripts only)
│   └── crisis_pipeline.py    ← Legacy CLI pipeline (CrisisPipeline class)
│
├── data/
│   ├── auth.db               ← SQLite (users, sessions, reset_tokens) — persisted via volume
│   ├── whitelist.json        ← ["email@a.com", ...] — controls who can register
│   ├── credit_ledger.json    ← {total_credits, manual_offset, tracked_used}
│   └── api_meta.json         ← Last API call metadata (headers, timestamp, status)
│
├── scripts/
│   ├── run_crisis_pipeline.py← CLI for legacy CrisisPipeline (not production path)
│   ├── validate_flow.py      ← BROKEN: imports non-existent src.data_loader
│   └── validate_openregister.py
│
├── deploy/
│   ├── nginx-agent.conf      ← Nginx proxy config for agent.dealcatcherai.com
│   └── server-setup.sh       ← DigitalOcean droplet setup script
│
└── .streamlit/
    └── config.toml           ← Dark theme; minimal toolbar
```

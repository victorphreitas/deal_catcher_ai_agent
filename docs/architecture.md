# Deal Catcher AI Agent — Architecture
## Status: PRODUCTION · Version 2.0 · Audited 2026-06-12

> This document reflects the fully deployed, German-localized production state as audited on 2026-06-12. It supersedes the v1.1 Streamlit-era specification. The platform has been rewritten as a React 19 + FastAPI full-stack application hosted on DigitalOcean behind Nginx.

---

## 0. Platform Overview

Deal Catcher AI Agent is a **Distressed M&A Intelligence Platform** targeting German Mittelstand companies. It automatically:

1. Ingests German company data via two parallel pipelines (OpenRegister API + North Data CSV upload)
2. Normalizes multi-year HGB/IFRS balance sheet data into PostgreSQL
3. Computes a deterministic **Crisis Score (0–100)** across 5 weighted financial blocks
4. Routes the score and narrative to an LLM cascade (Gemini 2.5 Flash → GPT-4o-mini → Mock) that writes executive reports in German
5. Generates cold outreach email drafts in the voice of a Senior PE Associate
6. Streams all results live to the browser via SSE (Server-Sent Events)
7. Dispatches HTML email reports via SMTP

---

## 1. Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | React 19.2, TypeScript 6, Vite 8 |
| **Backend** | Python 3.11, FastAPI 2.0 (async + BackgroundTasks) |
| **Database** | PostgreSQL 15-alpine (Docker-managed volume) |
| **Auth DB** | PostgreSQL 15 (shared pool — auth + North Data queries) |
| **ORM** | SQLAlchemy Core + ORM (declarative Base) |
| **LLM Cascade** | LangChain: Gemini 2.5 Flash → GPT-4o-mini → Mock |
| **Streaming** | Server-Sent Events (SSE) via asyncio.Queue EventBus |
| **Containerisation** | Docker Compose 3.9 |
| **Reverse Proxy** | Nginx (host-level, not containerised) |
| **Hosting** | DigitalOcean (domain: agent.dealcatcherai.com) |
| **Email** | Resend API (transactional) |

---

## 2. Repository Structure

```
Deal Catcher AI Agent/
├── docker-compose.yml              # Defines: postgres + backend services
├── docker-compose.override.yml     # Local dev overrides (APP_BASE_URL)
├── .env                            # All runtime secrets and configuration
├── cache_empresas.json             # OpenRegister API response cache (bind-mounted)
├── search_state.json               # OpenRegister pagination cursor (bind-mounted)
├── data/                           # Bind-mounted runtime data (auth.db et al.)
│
├── src/                            # Core Python engine (shared by backend + legacy)
│   ├── models.py                   # Pydantic v2: CompanyRaw, YearlyFinancials
│   ├── api_client.py               # OpenRegisterClient + map_api_response_to_company_raw()
│   ├── calculator.py               # Deterministic Crisis Score engine (0–100)
│   ├── llm_brain.py                # LLM cascade: Gemini → OpenAI → Mock; ExecutiveReport
│   ├── auth_service.py             # AuthService: sign-up, sign-in, session, password reset
│   ├── auth_db.py                  # SQLAlchemy Core: users, sessions, reset_tokens, whitelisted_emails
│   └── email_service.py            # SMTP HTML report builder + dispatcher
│
├── backend/                        # FastAPI application
│   ├── main.py                     # App factory, lifespan, CORS, rate limiter
│   ├── config.py                   # Settings (pydantic-settings, .env loader)
│   ├── database.py                 # SQLAlchemy engine + Base
│   ├── dependencies.py             # get_current_user, require_admin (JWT + DB session)
│   ├── limiter.py                  # SlowAPI rate limiter singleton
│   ├── Dockerfile
│   ├── routers/
│   │   ├── auth_router.py          # POST /api/auth/{sign-up,sign-in,sign-out,reset}
│   │   ├── scans_router.py         # POST /api/scans + GET /api/scans/{id}/stream (SSE)
│   │   ├── config_router.py        # GET/PATCH /api/config
│   │   └── admin_router.py         # Admin-only endpoints (whitelist management, etc.)
│   ├── models/
│   │   └── north_data.py           # ORM: NorthDataCompany + NdFinancialSnapshot
│   └── services/
│       ├── scan_runner.py          # run_scan_task() — BackgroundTask orchestrator
│       ├── etl_service.py          # process_north_data_csv() — CSV → PostgreSQL UPSERT
│       ├── north_data_search.py    # North Data search/filter queries
│       ├── event_bus.py            # EventBus: asyncio.Queue SSE distribution
│       └── config_service.py       # safe_set_key() — live .env patching
│
├── frontend/                       # React 19 / Vite SPA
│   └── src/
│       ├── App.tsx
│       ├── pages/                  # Route-level page components
│       ├── components/             # Reusable UI components
│       ├── contexts/               # React contexts (auth, scan state)
│       ├── hooks/                  # Custom hooks (useSSE, etc.)
│       ├── api/                    # Typed API client functions
│       └── types/                  # TypeScript type definitions
│
├── deploy/
│   ├── nginx-agent.conf            # Production Nginx config (agent.dealcatcherai.com)
│   └── server-setup.sh             # DigitalOcean droplet bootstrap script
│
└── docs/                           # Architecture and audit documentation
```

---

## 3. Production Infrastructure

### 3.1 Docker Compose Services

```
┌─────────────────────────────────────────────────────────────────────┐
│  HOST: DigitalOcean Droplet (agent.dealcatcherai.com)               │
│                                                                     │
│  ┌───────────────────────────────────────────────────────────────┐  │
│  │  Nginx (host process, not containerised)                      │  │
│  │  Port 80 / 443 (TLS via Certbot)                              │  │
│  │                                                               │  │
│  │  /                →  React SPA static files                   │  │
│  │  /api/*           →  127.0.0.1:8000 (FastAPI, buffered)       │  │
│  │  /api/scans/*/stream → 127.0.0.1:8000 (SSE, unbuffered)       │  │
│  └────────────────────────────┬──────────────────────────────────┘  │
│                               │                                     │
│  ┌────────────────────────────▼──────────────────────────────────┐  │
│  │  Docker Container: deal-catcher-api (FastAPI)                 │  │
│  │  Port: 127.0.0.1:8000:8000 (loopback-only)                    │  │
│  │  bind-mounts: ./data, ./.env, ./cache_empresas.json,          │  │
│  │               ./search_state.json                             │  │
│  └────────────────────────────┬──────────────────────────────────┘  │
│                               │  depends_on: postgres (healthy)     │
│  ┌────────────────────────────▼──────────────────────────────────┐  │
│  │  Docker Container: deal-catcher-postgres (PostgreSQL 15)      │  │
│  │  Port: 127.0.0.1:5432:5432 (loopback-only)                    │  │
│  │  Volume: postgres_data (named, persistent)                    │  │
│  │  Healthcheck: pg_isready (5 retries, 10s intervals)           │  │
│  └───────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

### 3.2 Nginx Routing (deploy/nginx-agent.conf)

| Location Pattern | Behaviour |
|---|---|
| `~^/api/scans/[^/]+/stream$` | `proxy_buffering off` — SSE stream (30 min read timeout) |
| `/api/` | Standard proxy to FastAPI (2 min read timeout) |
| `/` | React SPA with `try_files $uri /index.html` fallback |
| `~*.js\|css\|woff2` | 1-year immutable cache on Vite content-hashed assets |
| `= /health` | Proxied to FastAPI `/health` for external monitors |

**Key SSE note:** The SSE location block must appear before the generic `/api/` block. `proxy_buffering off` + `X-Accel-Buffering: no` ensures scan events are delivered in real time through Nginx without kernel-buffer delays.

---

## 4. M&A Data Engine

### 4.1 Pipeline A — OpenRegister (Live API)

```
React UI (scan config form)
    │  POST /api/scans  {config JSON}
    ▼
FastAPI scans_router
    │  BackgroundTask: run_scan_task(scan_id, config)  →  thread pool
    │  event_bus.create(scan_id)
    ▼
scan_runner.run_scan_task()
    │
    ├─► OpenRegisterClient.search_target_companies()
    │       POST api.openregister.de/v1/search/company
    │       Filters: net_income ≤ MAX, active=true, keywords
    │       Pagination: search_state.json cursor
    │       └─► list[company stubs]
    │
    ├─► For each company:
    │       OpenRegisterClient.get_company_financials(company_id)
    │           Cache HIT  → cache_empresas.json (avoids re-billing API credits)
    │           Cache MISS → GET /v1/company/{id} → save → return
    │       map_api_response_to_company_raw()
    │           → CompanyRaw (Pydantic v2)
    │
    ├─► Post-scrape filter gate (legal_form, founded_before)
    │
    ├─► compute_summary(company_raw)  [calculator.py]
    │       → CompanyFinancialSummary (score, category, narrative)
    │
    └─► analyze_company(summary, ReportGenerator())  [llm_brain.py]
            → LLMScoreResult  (emitted via SSE to React frontend)
```

### 4.2 Pipeline B — North Data CSV Upload

North Data exports a structured CSV (~49 columns) of German company financials. The ETL pipeline:

1. **Upload** — Admin POSTs CSV bytes to `/api/admin/north-data/upload`
2. **Parse** — `pandas.read_csv()` with UTF-8-SIG and ISO-8859-1 fallback
3. **Column mapping** — `_CSV_COL_MAP` maps both German (`.de`) and English (`.com`) North Data CSV headers to ORM columns
4. **German WZ / NACE code handling** — The `"Branche (WZ)"` column (WZ 2008 / NACE industry classification) maps to `industry_segment` in `NorthDataCompany`
5. **Management merge** — Multiple `"Ges. Vertreter 1/2/3"` columns are pre-merged into a single `management_names` field
6. **UPSERT** — `ON CONFLICT (row_hash) DO UPDATE` (row_hash = SHA-256 of `{register_id}::{register_court}`); safe to re-ingest the same CSV
7. **Snapshot log** — Each ingest also writes to `nd_financial_snapshots` (one row per company per financial year), enabling YoY M&A trend analysis

### 4.3 PostgreSQL Schema (North Data)

```
TABLE: north_data_companies
  Primary key:    id (SERIAL)
  Upsert anchor:  row_hash  CHAR(64) — SHA-256("{register_id}::{register_court}")
  Unique constraint: (register_id, register_court) NULLS NOT DISTINCT (PG 15+)

  Key M&A distress columns (indexed):
    crisis_score          NUMERIC(5,2)   — populated post-ingestion
    equity_eur            NUMERIC(20,2)  — negative = §19 InsO territory
    liabilities_eur       NUMERIC(20,2)
    cash_on_hand_eur      NUMERIC(20,2)
    earnings_cagr_pct     NUMERIC(8,2)   — cash-bleeding signal
    revenue_cagr_pct      NUMERIC(8,2)

TABLE: nd_financial_snapshots
  Temporal key: (register_id, register_court, financial_year) NULLS NOT DISTINCT
  One row per company per financial year; ON CONFLICT DO UPDATE refreshes
  financial columns while preserving ingested_at.

TABLE: north_data_companies FTS:
  GIN index on to_tsvector('german', coalesce(subject, ''))
  (requires pg_trgm; created once via migration)
```

### 4.4 Three M&A Acquisition Pillars (North Data)

| Pillar | Columns |
|---|---|
| Cash Bleeding | `earnings_cagr_pct`, `revenue_cagr_pct` |
| Insolvency Risk | `equity_eur` (< 0 = §19 InsO), `liabilities_eur` |
| Liquidation Value | `total_assets - liabilities`, `real_estate_eur` |

---

## 5. Crisis Score Engine (src/calculator.py)

The Crisis Score is **deterministic and computed entirely from balance sheet data**. The LLM never calculates or overrides it — it receives the score as an input and writes the executive narrative around it.

| Block | Max Points | Signal |
|---|---|---|
| 1 — Solvency / Equity | 45 | Equity ratio, erosion trend, Debt-to-Assets |
| 2 — Liquidity | 30 | Current Ratio < 1, NWC < 0, Quick Ratio, Cash Ratio |
| 3 — Refinancing Risk | 20 | Short-term liabilities share rising YoY |
| 4 — Working Capital | 10 | Abnormal YoY growth (>25%) in receivables, payables, inventory |
| 5 — Balance Sheet Quality | 5 | High intangibles vs. equity, abnormal accruals growth |

**Auto-escalation rule:** If Equity ≤ 0 **and** (Current Ratio < 1 **or** NWC < 0) → score floored to **minimum 70** (Acute Crisis), overriding the arithmetic sum.

| Score | Category |
|---|---|
| 0–29 | Stable |
| 30–49 | Strained |
| 50–69 | At Risk |
| 70–100 | Acute Crisis |

---

## 6. AI Pipeline (src/llm_brain.py)

### 6.1 LLM Cascade (Report Generation)

```
ReportGenerator.generate_report()

  Input: {crisis_score, crisis_category, narrative, publications_context}
  Language: "de" (German) or "en" (English) — controls system prompt selection

  1. [Optional] Qwen 2.5-7B  (USE_OPEN_SOURCE_LLM=true, HuggingFace endpoint)
          → JSON regex parse → ExecutiveReport
  2. Gemini 2.5 Flash        (primary production)
          → structured_output(ExecutiveReport) via LangChain
  3. GPT-4o-mini             (fallback)
          → structured_output(ExecutiveReport) via LangChain
  4. Mock                    (final fallback — always succeeds)
          → ExecutiveReport with placeholder N/A fields

  Output: (ExecutiveReport, provider_str)
```

### 6.2 LLM Cascade (Outreach Draft Generation)

```
ReportGenerator.generate_outreach_draft()

  Input: company_name, management_names, is_profit_hidden, language, industry, address
  Persona: Senior PE Associate, Frankfurt M&A fund, German Mittelstand focus

  Cascade: Gemini 2.5 Flash → GPT-4o-mini → None (no mock for outreach)

  Output: plain-text email body (German or English)
  Triggered only when: generate_drafts=True AND score ≥ outreach_min_score
```

### 6.3 Handelsregister Publications Injection

When `CompanyRaw.publications` is present, `_format_publications_for_prompt()` prepends up to 10 original German Handelsregister announcement texts to the LLM narrative. This allows the LLM to cite exact legal wording (insolvency, liquidation notices) in `next_review_steps` and `data_gaps`.

### 6.4 Output — ExecutiveReport (Pydantic)

All fields are enforced in German business language by the system prompt. Fields: `executive_summary`, `top_warning_signals` (up to 5), `diagnosis_solvency`, `diagnosis_liquidity`, `diagnosis_refinancing`, `diagnosis_working_capital`, `diagnosis_balance_sheet_quality`, `data_gaps`, `next_review_steps`.

---

## 7. SSE Streaming Architecture

```
Browser (EventSource: /api/scans/{scan_id}/stream)
    ▲
    │  event: step        {"message": "..."}
    │  event: company_fetched
    │  event: company_analyzed  {score, report, contact fields...}
    │  event: email_sent
    │  event: done        {"total": N, "page": P}
    │  event: error
    │
Nginx  (proxy_buffering OFF for /api/scans/*/stream)
    │
FastAPI scans_router GET /api/scans/{scan_id}/stream
    │  StreamingResponse (media_type="text/event-stream")
    │  event_bus.subscribe(scan_id) — async generator
    │
EventBus (asyncio.Queue per scan)
    │  loop.call_soon_threadsafe()  ← thread-safe bridge
    │
run_scan_task() in ThreadPoolExecutor
    │  event_bus.emit(scan_id, event_type, data)
    │
    └── OpenRegister API → calculator.py → llm_brain.py
```

**Keepalive:** The SSE generator sends `": keepalive\n\n"` every 30 seconds while waiting, preventing proxy connection timeouts during long LLM calls.

---

## 8. Environment Variables

| Variable | Service | Description |
|---|---|---|
| `DATABASE_URL` | backend, auth | PostgreSQL connection string |
| `POSTGRES_USER/PASSWORD/DB` | docker-compose | PostgreSQL container credentials |
| `ADMIN_EMAIL` | auth_service, docker-compose | Email address that receives `is_admin=True` on sign-up |
| `JWT_SECRET` | dependencies.py | HS256 signing secret (auto-generated on first startup) |
| `APP_BASE_URL` | auth_service | Base URL for password reset links |
| `OPENREGISTER_API_KEY` | api_client.py | Bearer token for OpenRegister REST API |
| `SEARCH_BATCH_SIZE` | scan_runner | Companies per search page (default: 10) |
| `TARGET_KEYWORDS` | scan_runner | Comma-separated sector keywords |
| `MAX_NET_INCOME_EUR` | scan_runner | Distress filter threshold (default: 1,000,000 EUR) |
| `GOOGLE_API_KEY` | llm_brain.py | Gemini 2.5 Flash API key |
| `OPENAI_API_KEY` | llm_brain.py | GPT-4o-mini fallback key |
| `HUGGINGFACEHUB_API_TOKEN` | llm_brain.py | Optional Qwen token |
| `USE_OPEN_SOURCE_LLM` | llm_brain.py | Enable Qwen first in cascade (default: false) |
| `RESEND_API_KEY` | auth_service | Resend transactional email API key |
| `EMAIL_FROM` | auth_service | Sender address for auth emails |
| `SMTP_HOST/PORT/USER/PASSWORD` | email_service | Gmail SMTP for executive report dispatch |
| `GENERATE_OUTREACH_DRAFTS` | scan_runner | Enable outreach draft generation (default: false) |
| `OUTREACH_MIN_SCORE` | scan_runner | Minimum crisis score for outreach draft (default: 50) |
| `REPORT_LANGUAGE` | scan_runner | `de` or `en` — LLM output language (default: de) |

---

## 9. Certification

```
┌─────────────────────────────────────────────────────────────────┐
│  DEAL CATCHER AI AGENT — ARCHITECTURE v2.0                      │
│  ✓ Codebase audited: 2026-06-12                                 │
│  ✓ React 19 / FastAPI / PostgreSQL full-stack verified          │
│  ✓ North Data ETL pipeline + WZ industry code handling mapped   │
│  ✓ LLM cascade (Gemini → OpenAI → Mock) documented              │
│  ✓ SSE streaming architecture traced end-to-end                 │
│  ✓ Auth Gatekeeper (whitelist, ADMIN_EMAIL, JWT) specified       │
│  ✓ Production Nginx + DigitalOcean deployment verified          │
│  Architecture Tier: Production-Grade                            │
└─────────────────────────────────────────────────────────────────┘
```

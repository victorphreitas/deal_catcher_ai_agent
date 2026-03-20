# Authentication Architecture — Deal Catcher AI Agent
## Updated Flow Documentation · v1.1

---

## System Architecture Diagram

```
╔══════════════════════════════════════════════════════════════════════════════╗
║                         DEAL CATCHER AI AGENT                              ║
║                    Distressed M&A Intelligence Platform                    ║
╚══════════════════════════════════════════════════════════════════════════════╝

  Browser / Client
       │
       │  HTTP request (cookie: dc_session_token)
       ▼
╔══════════════════════════════════════════════════════════════════════════════╗
║  LAYER 0 — AUTH GATEWAY          [auth_gate.py]                            ║
║  ─────────────────────────────────────────────────────────────────────────  ║
║                                                                              ║
║   ┌─────────────────────┐  ┌──────────────────────┐  ┌───────────────────┐  ║
║   │   SIGN-IN FORM      │  │   SIGN-UP FORM       │  │  FORGOT PASSWORD  │  ║
║   │                     │  │                      │  │                   │  ║
║   │  Email + Password   │  │  Email + Password    │  │  Email only       │  ║
║   │  bcrypt.checkpw()   │  │  + Confirm           │  │  → HMAC token     │  ║
║   │                     │  │  bcrypt.hashpw(r=12) │  │  → 15-min link    │  ║
║   │  → long-lived token │  │  → save to SQLite    │  │  → email dispatch │  ║
║   │    (10 years TTL)   │  │  → long-lived token  │  │                   │  ║
║   └──────────┬──────────┘  └──────────┬───────────┘  └──────┬────────────┘  ║
║              │                        │                      │               ║
║              └────────────────────────┼──────────────────────┘               ║
║                                       │                                      ║
║   ┌───────────────────────────────────▼───────────────────────────────────┐  ║
║   │              src/auth_service.py — AuthService                        │  ║
║   │   sign_up()  sign_in()  verify_session()  request_password_reset()    │  ║
║   │   complete_password_reset()  sign_out()  _dispatch() [SMTP]           │  ║
║   └───────────────────────────────────┬───────────────────────────────────┘  ║
║                                       │                                      ║
║   ┌───────────────────────────────────▼───────────────────────────────────┐  ║
║   │              src/auth_db.py — SQLite (data/auth.db)                   │  ║
║   │   Table: users         — id, email, password_hash, created_at        │  ║
║   │   Table: sessions      — token (512-bit), user_id, expires_at        │  ║
║   │   Table: reset_tokens  — token, email, expires_at, used              │  ║
║   └───────────────────────────────────────────────────────────────────────┘  ║
║                                                                              ║
║   Persistent Cookie: dc_session_token (max_age = 10 years)                  ║
╚═════════════════════════════╦════════════════════════════════════════════════╝
                              │ AuthService.verify_session(token) → UserRecord
                              │ ✓ valid + not expired → pass through
                              │ ✗ invalid / expired → render auth forms
                              ▼
╔══════════════════════════════════════════════════════════════════════════════╗
║  LAYER 1 — STREAMLIT UI           [app.py]                                 ║
║  ─────────────────────────────────────────────────────────────────────────  ║
║                                                                              ║
║   ◈ Deal Catcher M&A                     [session pill]  ↩ Sign out        ║
║   ─────────────────────────────────────────────────────────────────────      ║
║   [ Market & Targets ] [ Outreach Engine ] [ Executive Report ]             ║
║                                                                              ║
║   • Keywords, Batch Size, Max Net Income (EUR)                              ║
║   • Outreach drafts toggle · Min score slider · Language selector           ║
║   • Email recipient · Send toggle                                           ║
║   • [ LAUNCH MARKET SCAN ] ──────────────────────────────────────────────   ║
║                                                                              ║
╚═════════════════════════════╦════════════════════════════════════════════════╝
                              │ subprocess.Popen(["python", "main.py"])
                              │ Streams stdout lines, detects step markers
                              ▼
╔══════════════════════════════════════════════════════════════════════════════╗
║  LAYER 2 — DEAL CATCHER ENGINE      [main.py]                              ║
║  ─────────────────────────────────────────────────────────────────────────  ║
║                                                                              ║
║  Step 1: Market Fetch                                                        ║
║  ┌─────────────────────────────────────────────────────────────────────┐    ║
║  │  src/api_client.py — OpenRegisterClient                             │    ║
║  │  POST /v1/search/company {net_income≤MAX, active=true, keywords}    │    ║
║  │  GET  /v1/company/{id}   (cache-first: cache_empresas.json)         │    ║
║  │  map_api_response_to_company_raw() → CompanyRaw (Pydantic)          │    ║
║  └─────────────────────────────────────┬───────────────────────────────┘    ║
║                                        │                                     ║
║  Step 2: Deterministic Scoring         ▼                                     ║
║  ┌─────────────────────────────────────────────────────────────────────┐    ║
║  │  src/calculator.py — compute_summary(CompanyRaw)                    │    ║
║  │                                                                      │    ║
║  │  Block 1 — Solvency / Equity       (max 45 pts)                     │    ║
║  │  Block 2 — Liquidity Ratios        (max 30 pts)                     │    ║
║  │  Block 3 — Refinancing Risk        (max 20 pts)                     │    ║
║  │  Block 4 — Working Capital         (max 10 pts)                     │    ║
║  │  Block 5 — Balance Sheet Quality   (max  5 pts)                     │    ║
║  │  Auto-escalation: equity≤0 → min score 70                           │    ║
║  │  → CompanyFinancialSummary (score, category, narrative for LLM)     │    ║
║  └─────────────────────────────────────┬───────────────────────────────┘    ║
║                                        │                                     ║
║  Step 3: LLM Report Generation         ▼                                     ║
║  ┌─────────────────────────────────────────────────────────────────────┐    ║
║  │  src/llm_brain.py — analyze_company(summary, ReportGenerator())     │    ║
║  │                                                                      │    ║
║  │  Cascade:  [Qwen 2.5-7B]  →  Gemini 2.5 Flash  →  GPT-4o-mini     │    ║
║  │            (optional flag)   (primary prod.)      (fallback)        │    ║
║  │                                           ↓                         │    ║
║  │                                      Mock fallback                  │    ║
║  │                                                                      │    ║
║  │  Output: ExecutiveReport (Pydantic, all German) + outreach draft    │    ║
║  │  → LLMScoreResult (score + executive report + contact fields)       │    ║
║  └─────────────────────────────────────┬───────────────────────────────┘    ║
║                                        │                                     ║
║  Step 4: Report Dispatch               ▼                                     ║
║  ┌─────────────────────────────────────────────────────────────────────┐    ║
║  │  src/email_service.py — send_executive_report(results, recipient)   │    ║
║  │  _build_html() → full M&A HTML email (table + detail blocks)        │    ║
║  │  SMTP (Gmail, TLS 587) → dispatch to EMAIL_TO                       │    ║
║  └─────────────────────────────────────────────────────────────────────┘    ║
║                                                                              ║
╚══════════════════════════════════════════════════════════════════════════════╝


  ┌───────────────────────────────────────────────────────────────────────────┐
  │  EXTERNAL SERVICES                                                        │
  │                                                                           │
  │  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────────┐   │
  │  │  OpenRegister    │  │  Gemini 2.5 Flash│  │  GPT-4o-mini (OAI)   │   │
  │  │  api.openregiste │  │  (primary LLM)   │  │  (LLM fallback)      │   │
  │  │  r.de/v1         │  └──────────────────┘  └──────────────────────┘   │
  │  └──────────────────┘                                                    │
  │  ┌──────────────────┐  ┌──────────────────────────────────────────────┐  │
  │  │  Gmail SMTP      │  │  HuggingFace Endpoint (Qwen, optional flag)  │  │
  │  │  :587 STARTTLS   │  └──────────────────────────────────────────────┘  │
  │  └──────────────────┘                                                    │
  └───────────────────────────────────────────────────────────────────────────┘
```

---

## Auth State Machine

```
  [ Browser visits app.py ]
           │
           ▼
  ┌─────────────────────┐
  │  Cookie present?    │──── NO ──────► [ Render Auth Forms ] ◄─┐
  └─────────┬───────────┘                        │               │
            │ YES                                 │               │
            ▼                                     │               │
  ┌─────────────────────┐                         │               │
  │  verify_session()   │──── INVALID ────────────┘               │
  └─────────┬───────────┘    (expired / not found)                 │
            │ VALID                                                 │
            ▼                                                       │
  ┌─────────────────────┐                                           │
  │  st.session_state   │ ◄── sets authenticated=True              │
  │  ["authenticated"]  │     user_email, session_token            │
  └─────────┬───────────┘                                           │
            │                                                       │
            ▼                                                       │
  ╔═════════════════════╗                                           │
  ║  Main App Renders   ║                                           │
  ║  (app.py continues) ║                                           │
  ╚═════════════════════╝                                           │
            │                                                       │
    [ Sign Out Click ]                                              │
            │                                                       │
            ├── auth.sign_out(token)  → delete from sessions table │
            ├── cookies.remove("dc_session_token")                  │
            ├── st.session_state cleared                            │
            └── st.rerun() ─────────────────────────────────────────┘
```

---

## Password Recovery Flow

```
  User submits email
       │
       ▼
  request_password_reset(email)
       │
       ├── [ALWAYS] st.success("If registered, a link was sent")  ← anti-enumeration
       │
       ├── email NOT in DB?
       │        └── return silently (no error, no action)
       │
       └── email IN DB?
                │
                ├── Delete any existing reset_tokens for this email
                │
                ├── Generate token = secrets.token_urlsafe(64)
                │
                ├── Save to reset_tokens (expires_at = now + 900s)
                │
                └── SMTP → reset email with link:
                           {APP_BASE_URL}/?reset_token={token}
                                 │
                                 ▼
                       User clicks link in email
                                 │
                                 ▼
                       app.py reads ?reset_token=...
                                 │
                                 ▼
                       _render_reset_form() shown
                                 │
                                 ▼
                       complete_password_reset(token, new_pwd)
                                 │
                                 ├── Token not found / expired → error
                                 ├── Token already used → error
                                 └── Token valid →
                                       bcrypt.hashpw(new_pwd)
                                       UPDATE users SET password_hash
                                       Mark token as used
                                       DELETE all active sessions for email
                                       → "Password updated. Please sign in."
```

---

## Database Schema

```
data/auth.db  (SQLite · WAL mode · gitignored)

┌─────────────────────────────────────────────────────────────┐
│  TABLE: users                                               │
│  ─────────────────────────────────────────────────────────  │
│  id            INTEGER  PRIMARY KEY AUTOINCREMENT           │
│  email         TEXT     UNIQUE NOT NULL  (lowercase)        │
│  password_hash TEXT     NOT NULL  (bcrypt, $2b$12$...)      │
│  created_at    INTEGER  (Unix timestamp)                    │
│  is_active     BOOLEAN  DEFAULT TRUE                        │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│  TABLE: sessions                                            │
│  ─────────────────────────────────────────────────────────  │
│  id            INTEGER  PRIMARY KEY AUTOINCREMENT           │
│  token         TEXT     UNIQUE  (512-bit URL-safe, ~86 chr) │
│  user_id       INTEGER  (FK → users.id)                     │
│  email         TEXT                                         │
│  created_at    INTEGER                                      │
│  expires_at    INTEGER  (now + 315,360,000 sec / ~10 yrs)  │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│  TABLE: reset_tokens                                        │
│  ─────────────────────────────────────────────────────────  │
│  id            INTEGER  PRIMARY KEY AUTOINCREMENT           │
│  token         TEXT     UNIQUE  (512-bit URL-safe)          │
│  email         TEXT                                         │
│  created_at    INTEGER                                      │
│  expires_at    INTEGER  (now + 900 sec / 15 min)            │
│  used          BOOLEAN  DEFAULT FALSE                       │
└─────────────────────────────────────────────────────────────┘
```

---

## Security Properties

| Property | Mechanism | Detail |
|---|---|---|
| Password storage | bcrypt | `rounds=12` — ~300ms per hash; brute-force resistant |
| Session tokens | `secrets.token_urlsafe(64)` | 512 bits of entropy; cryptographically random |
| Session lifetime | 10 years TTL | Stored in HTTP cookie + SQLite; "remember me forever" |
| Reset tokens | `secrets.token_urlsafe(64)` | Single-use · 15-minute window · destroyed after use |
| Email enumeration | Constant-time response | Same message whether email exists or not |
| Timing attacks | Dummy bcrypt on miss | Even invalid emails run a bcrypt check to normalise latency |
| Post-reset security | All sessions revoked | Forces re-login after password change |
| Cookie storage | `streamlit-cookies-controller` | HTTP cookie; `max_age=315360000` (10 years) |
| DB concurrency | SQLite WAL mode | Safe for multi-worker Streamlit; avoids write locks |

---

## File Inventory (Auth Layer)

```
src/
├── auth_db.py          ← SQLAlchemy Core schema + init_db()
└── auth_service.py     ← AuthService: all business logic + email dispatch

auth_gate.py            ← Streamlit UI gate (sign-in / sign-up / forgot /
                           reset forms + cookie management)

data/
└── auth.db             ← SQLite database (auto-created, gitignored)
```

**Add to `.gitignore`:**
```
data/auth.db
data/
```

**New environment variables (`.env`):**
```
APP_BASE_URL=http://localhost:8501   # For reset email deep links
SECRET_KEY=<generate: python -c "import secrets; print(secrets.token_hex(32))">
```

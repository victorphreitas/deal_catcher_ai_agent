# Deal Catcher AI Agent — Architecture

> Last updated: 2026-03-21

---

## 1. System Overview

Deal Catcher is a **Distressed M&A Intelligence Agent** built on Streamlit. It queries the [OpenRegister.de](https://openregister.de) API to surface financially distressed German companies, scores them deterministically using a proprietary Crisis Score algorithm, and drafts personalized outreach emails via an LLM chain. The UI is private-access only, served to two users: the Admin (Victor) and a high-profile client.

```
Browser (Admin / Client)
        │  HTTPS :8501
        ▼
┌─────────────────────────────────────────────────────┐
│  Streamlit App  (app.py)                            │
│  ├── Auth Gate  (auth_gate.py)                      │
│  ├── Dashboard  (tabs 1–4)                          │
│  └── ROI Dashboard  (roi_dashboard.py)              │
└─────────────┬───────────────────────────────────────┘
              │ subprocess.Popen
              ▼
┌─────────────────────────────────────────────────────┐
│  Crisis Pipeline  (main.py)                         │
│  ├── OpenRegisterClient  (src/api_client.py)        │
│  ├── CrisisScore calculator  (src/calculator.py)    │
│  └── LLM Brain  (src/llm_brain.py)                 │
└─────────────┬───────────────────────────────────────┘
              │ read / write
              ▼
┌─────────────────────────────────────────────────────┐
│  Persistent State  (data/ volume)                   │
│  ├── credit_ledger.json                             │
│  ├── api_meta.json                                  │
│  ├── cache_empresas.json  (API response cache)      │
│  └── search_state.json    (pagination cursor)       │
└─────────────────────────────────────────────────────┘
```

---

## 2. Role-Based Access Control (RBAC)

Access is **email-based**. All users authenticate through a SQLite-backed auth layer before any UI is rendered.

| Feature | Admin | Client |
|---|---|---|
| Tab 1 — Market & Targets | ✅ | ✅ |
| Tab 2 — Outreach Engine | ✅ | ✅ |
| Tab 3 — Executive Report | ✅ | ✅ |
| Tab 4 — Infrastructure (API credits, rate limits, ledger calibration) | ✅ **Admin only** | ❌ hidden |
| Launch Market Scan | ✅ | ✅ |

**Implementation** (`app.py:503`):

```python
_ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "victorphreitas@gmail.com")
_is_admin = (st.session_state.get("user_email", "")).strip().lower() == _ADMIN_EMAIL.lower()
```

The admin email is injected at deploy time via the `ADMIN_EMAIL` environment variable. No code change is required to rotate the admin account.

### Auth Layer Components

| File | Role |
|---|---|
| `src/auth_db.py` | SQLAlchemy schema — `users`, `sessions`, `reset_tokens` tables in SQLite (`auth.db`) |
| `src/auth_service.py` | Sign-up, sign-in (bcrypt), session tokens, password-reset flow |
| `auth_gate.py` | Streamlit UI gate + persistent browser cookie (`dc_session_token`) |

---

## 3. JSON-Based Credit Tracking

OpenRegister does not expose a credit-balance API endpoint. The pipeline maintains a **local ledger** as a workaround.

### Files

| File | Writer | Reader |
|---|---|---|
| `data/credit_ledger.json` | `src/api_client._track_credits()` (subprocess) · `app.py` tab 4 calibration form (UI) | `src/api_meta.read_credit_ledger()` |
| `data/api_meta.json` | `src/api_client._write_api_meta()` (subprocess) | `src/api_meta.read_meta()` |

### Ledger Schema

```json
{
  "total_credits":  5000,
  "manual_offset":  1200,
  "tracked_used":    340,
}
```

- **`total_credits`** — Monthly plan limit. Set manually by Admin in the Infrastructure tab.
- **`manual_offset`** — Credits consumed before local tracking began. Admin-calibrated.
- **`tracked_used`** — Automatically incremented after every live API call, using known per-endpoint costs (`POST /v1/search/company` = 1 credit, `GET /v1/company/{id}` = 10 credits).
- Derived fields (`credits_used`, `credits_remaining`, `used_pct`) are computed at read-time in `read_credit_ledger()` — never written to disk.

### Write Safety

All writes use an **atomic tmp-file rename** pattern:

```python
tmp = _LEDGER_PATH.with_suffix(".tmp")
tmp.write_text(json.dumps(ledger, ...), encoding="utf-8")
tmp.replace(_LEDGER_PATH)          # atomic on POSIX filesystems
```

This prevents JSON corruption (a partial write is never observed). For 2-3 concurrent users the remaining risk — two `main.py` subprocesses both reading `tracked_used` before either write lands — is a minor **credit undercount** of at most one scan's worth of calls. This is acceptable; the ledger is an approximation by design.

---

## 4. Concurrency Audit (2-3 Concurrent Users)

Streamlit serves each browser tab as a separate **thread** within one process. The scan engine (`main.py`) is launched as a **subprocess** per click.

### Risk Matrix

| Resource | Concurrent risk | Severity | Mitigation |
|---|---|---|---|
| `data/credit_ledger.json` | Two subprocesses read same `tracked_used`, each adds their cost, second write wins — net undercount | Low | Tmp-rename prevents corruption; small numeric error is acceptable |
| `data/api_meta.json` | Second subprocess overwrites first's headers; stale UI data | Negligible | Read-only in UI; next scan corrects it |
| `data/search_state.json` | Both processes read same `last_page_processed`; both scan page N | Low | Duplicate scan = wasted credits, not data loss |
| `.env` (set_key writes) | UI writes settings while subprocess reads them | Very low | Subprocess reads env at startup; `.env` reload via `load_dotenv` is read-only |
| `auth.db` (SQLite) | Multiple concurrent sign-ins / session verifications | Safe | SQLAlchemy + SQLite WAL mode handles concurrent reads/single writer |

**Verdict**: Safe for 2 concurrent users with no code changes needed. A `filelock` on the ledger would eliminate the undercount risk if you scale to >5 users or run scheduled scans in parallel.

---

## 5. Docker Deployment Architecture

### Container Strategy

One Docker container runs the full stack. The `data/` directory, `.env`, and `auth.db` are mounted as host volumes so state survives container rebuilds.

```
DigitalOcean Droplet
├── /opt/deal-catcher/          ← git clone lives here
│   ├── .env                    ← secrets, mounted into container
│   ├── auth.db                 ← SQLite user database, mounted
│   ├── data/                   ← JSON state files, mounted
│   ├── Dockerfile
│   └── docker-compose.yml
└── Docker Engine
    └── deal-catcher-app        ← container (port 8501)
```

### Key Design Decisions

- **Single container** — the pipeline runs as a subprocess inside the same container. No inter-container IPC needed.
- **Volume mounts** — `data/`, `.env`, and `auth.db` are bind-mounted from the host. Data survives `docker compose down && docker compose up`.
- **Environment variables** — all secrets (`OPENREGISTER_API_KEY`, `ADMIN_EMAIL`, SMTP credentials, LLM API keys) are passed via `.env`. The image contains no secrets.
- **Restart policy** — `unless-stopped` ensures the app recovers from crashes or droplet reboots automatically.

### Port Exposure

| Port | Purpose |
|---|---|
| `8501` | Streamlit UI (HTTP). Put Nginx/Caddy in front for HTTPS in production. |

---

## 6. Environment Variables Reference

| Variable | Required | Example | Notes |
|---|---|---|---|
| `ADMIN_EMAIL` | Yes | `victorphreitas@gmail.com` | Determines who sees the Infrastructure tab |
| `OPENREGISTER_API_KEY` | Yes | `or_live_xxx` | OpenRegister API key |
| `OPENAI_API_KEY` | If using OpenAI LLM | `sk-...` | Fallback LLM provider |
| `GOOGLE_API_KEY` | If using Gemini LLM | `AIza...` | Fallback LLM provider |
| `HUGGING_FACE_HUB_TOKEN` | If using local HF model | `hf_...` | For DragonLLM/Llama-Open-Finance |
| `EMAIL_TO` | Optional | `victor@example.com` | Executive report recipient |
| `SMTP_HOST` | If email enabled | `smtp.gmail.com` | |
| `SMTP_PORT` | If email enabled | `587` | |
| `SMTP_USER` | If email enabled | `you@gmail.com` | |
| `SMTP_PASS` | If email enabled | `app-password` | Gmail app password |
| `SEND_EMAIL` | Optional | `true` | Toggle report emails |
| `TARGET_KEYWORDS` | Optional | `Tanklager,Mineralöl` | Sector filter |
| `SEARCH_BATCH_SIZE` | Optional | `10` | Companies fetched per scan |
| `MAX_NET_INCOME_EUR` | Optional | `1000000` | Distress filter ceiling |
| `GENERATE_OUTREACH_DRAFTS` | Optional | `true` | Enable AI email drafts |
| `OUTREACH_MIN_SCORE` | Optional | `50` | Minimum crisis score for drafts |
| `OUTREACH_DRAFT_LANGUAGE` | Optional | `de` | `de` or `en` |

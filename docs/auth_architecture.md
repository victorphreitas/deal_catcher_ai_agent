# Auth Architecture — Deal Catcher AI Agent
## Security Model v2.0 · Audited 2026-06-12

> This document supersedes the v1.1 auth spec. The authentication layer now uses PostgreSQL (shared pool with North Data), Resend for transactional email, and a dual JWT + DB-session validation pattern exposed via FastAPI.

---

## 1. Security Principles

### 1.1 Fail-Closed Whitelist

Access is **denied by default**. Registration is only possible for email addresses that appear in the `whitelisted_emails` PostgreSQL table. If the whitelist table is non-empty and the registering email is not present, registration is rejected immediately with a German-language error message. There is no self-service sign-up path.

**Whitelist management:**
- Stored in `whitelisted_emails` table (PostgreSQL, shared pool)
- Managed via `src/auth_service.read_whitelist()` and `write_whitelist()`
- Admin-only API endpoints (`require_admin` dependency) expose CRUD operations
- Whitelist entries are normalized to lowercase and deduplicated atomically

### 1.2 Admin Role via ADMIN_EMAIL

The `ADMIN_EMAIL` environment variable (injected via Docker Compose) designates a single superuser email address. When a user signs up with an email matching `ADMIN_EMAIL`, the `is_admin` column in the `users` table is set to `True` at account creation time. All subsequent `require_admin` FastAPI dependency checks query this column — **the environment variable is only consulted at sign-up, not at every request.**

### 1.3 Anti-Enumeration Defence

All failure paths for sign-in, sign-up, and password reset return identical generic messages. For sign-in on an unknown email, a dummy bcrypt check (`rounds=4`) is performed to normalize response latency, defeating timing-based user enumeration attacks.

### 1.4 Post-Reset Session Invalidation

On a successful password reset, **all active sessions for that email are deleted**. This forces a re-login after a password change, preventing session hijacking via an old stolen token.

---

## 2. Architecture Diagram

```
Browser (React SPA)
    │
    │  Cookie: dc_api_token (httpOnly JWT, set by /api/auth/sign-in)
    ▼
┌──────────────────────────────────────────────────────────────────┐
│  Nginx  (agent.dealcatcherai.com)                                │
│  Forwards Cookie header on all /api/* proxies                    │
└─────────────────────────────┬────────────────────────────────────┘
                              │
┌─────────────────────────────▼────────────────────────────────────┐
│  FastAPI backend/dependencies.py — get_current_user()            │
│                                                                  │
│  1. Read dc_api_token cookie from request                        │
│  2. jwt.decode(token, JWT_SECRET, algorithms=["HS256"])          │
│     → extract session_token from payload                         │
│  3. AuthService.verify_session(session_token)                    │
│     → hit PostgreSQL sessions table                              │
│     → check expires_at > now()                                   │
│     → load users row, check is_active                            │
│     → return UserRecord | raise HTTP 401                         │
│                                                                  │
│  require_admin():                                                │
│     → UserRecord.is_admin must be True → else HTTP 403           │
└─────────────────────────────┬────────────────────────────────────┘
                              │  Authenticated UserRecord
                              ▼
                    Protected route handlers
```

---

## 3. Auth Flows

### 3.1 Sign-Up Flow

```
POST /api/auth/sign-up  {email, password}
    │
    ▼
AuthService.sign_up(email, password)
    │
    ├─ Validate: password length ≥ 12 chars
    │
    ├─ Whitelist check:
    │     read_whitelist() → query whitelisted_emails table
    │     if whitelist non-empty AND email NOT in whitelist
    │         → 400 "Zugriff verweigert. Diese E-Mail-Adresse ist nicht autorisiert."
    │
    ├─ Duplicate check:
    │     _get_user_by_email(email) → if found → 400 "Konto existiert bereits."
    │
    ├─ Hash password: bcrypt.hashpw(password, bcrypt.gensalt(rounds=12))
    │
    ├─ Determine admin flag:
    │     os.getenv("ADMIN_EMAIL").lower() == email → is_admin=True
    │
    ├─ INSERT INTO users (email, password_hash, created_at, is_active, is_admin)
    │
    ├─ _create_session(user_id, email)
    │     token = secrets.token_urlsafe(64)   # 512-bit, URL-safe
    │     expires_at = now + 30 days (SESSION_TTL_SECONDS = 2,592,000)
    │     INSERT INTO sessions (token, user_id, email, created_at, expires_at)
    │     → SessionRecord
    │
    ├─ _send_welcome_email(email)  via Resend API
    │
    └─ Return: (True, "Konto erstellt.", SessionRecord)
```

### 3.2 Sign-In Flow

```
POST /api/auth/sign-in  {email, password}
    │
    ▼
AuthService.sign_in(email, password)
    │
    ├─ _get_user_by_email(email)
    │     NOT FOUND → dummy bcrypt (rounds=4, timing normalisation) → 401 generic error
    │
    ├─ user["is_active"] == False → 401 generic error
    │
    ├─ bcrypt.checkpw(password, stored_hash)
    │     FAIL → 401 generic error
    │     PASS →
    │
    ├─ _create_session(user_id, email)  → new 30-day SessionRecord
    │
    └─ Return: (True, "Signed in successfully.", SessionRecord)

→ Frontend receives SessionRecord.token, wraps it in a JWT:
    jwt.encode({"session_token": token, ...}, JWT_SECRET, "HS256")
    Set as httpOnly cookie: dc_api_token
```

### 3.3 Session Verification Flow (every authenticated request)

```
Request arrives with Cookie: dc_api_token=<JWT>
    │
    ▼
jwt.decode(cookie, JWT_SECRET, algorithms=["HS256"])
    INVALID / EXPIRED → HTTP 401
    │
    ▼
payload["session_token"] → raw 512-bit session token
    │
    ▼
AuthService.verify_session(token)
    │
    ├─ SELECT FROM sessions WHERE token = ?
    │     NOT FOUND → return None → HTTP 401
    │
    ├─ session["expires_at"] <= now() → _revoke_session(token) → HTTP 401
    │
    ├─ _get_user_by_email(session["email"])
    │     NOT FOUND or is_active=False → return None → HTTP 401
    │
    └─ Return: UserRecord(id, email, created_at, is_active, is_admin)
```

### 3.4 Password Reset Flow

```
POST /api/auth/forgot-password  {email}
    │
    ▼
AuthService.request_password_reset(email)
    │
    ├─ [ALWAYS] Return generic: "If registered, a link was sent."  ← anti-enumeration
    │
    ├─ email NOT in DB → return silently
    │
    └─ email IN DB →
        ├─ DELETE existing reset_tokens for this email
        │
        ├─ raw_token = secrets.token_urlsafe(64)
        │   token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        │   [ONLY the hash is stored — raw token only ever exists in the email link]
        │
        ├─ INSERT INTO reset_tokens (token=hash, email, expires_at=now+900s, used=False)
        │
        └─ Resend API → email with link:
               {APP_BASE_URL}/reset-password?token={raw_token}

POST /api/auth/reset-password  {token, new_password}
    │
    ▼
AuthService.complete_password_reset(token, new_password)
    │
    ├─ Validate: new_password length ≥ 12 chars
    │
    ├─ token_hash = sha256(token)
    │   SELECT FROM reset_tokens WHERE token = token_hash
    │     NOT FOUND → "Ungültiger oder abgelaufener Reset-Link."
    │
    ├─ rt["used"] == True → "Dieser Reset-Link wurde bereits verwendet."
    │
    ├─ rt["expires_at"] <= now() → "Dieser Reset-Link ist abgelaufen."
    │
    ├─ bcrypt.hashpw(new_password, gensalt(12))
    │   UPDATE users SET password_hash = new_hash WHERE email = rt["email"]
    │   UPDATE reset_tokens SET used = True WHERE token = token_hash
    │
    ├─ DELETE FROM sessions WHERE email = rt["email"]   ← all sessions invalidated
    │
    └─ Return: (True, "Passwort aktualisiert. Bitte mit dem neuen Passwort anmelden.")
```

---

## 4. Database Schema

```
PostgreSQL 15 (shared pool — auth + North Data)

┌───────────────────────────────────────────────────────────────┐
│  TABLE: users                                                 │
│  ─────────────────────────────────────────────────────────    │
│  id            SERIAL   PRIMARY KEY                           │
│  email         TEXT     UNIQUE NOT NULL  (stored lowercase)   │
│  password_hash TEXT     NOT NULL  (bcrypt $2b$12$...)         │
│  created_at    INTEGER  (Unix timestamp)                      │
│  is_active     BOOLEAN  DEFAULT TRUE                          │
│  is_admin      BOOLEAN  DEFAULT FALSE                         │
└───────────────────────────────────────────────────────────────┘

┌───────────────────────────────────────────────────────────────┐
│  TABLE: sessions                                              │
│  ─────────────────────────────────────────────────────────    │
│  id            SERIAL   PRIMARY KEY                           │
│  token         TEXT     UNIQUE  (512-bit URL-safe, ~86 chars) │
│  user_id       INTEGER  (FK → users.id)                       │
│  email         TEXT                                           │
│  created_at    INTEGER                                        │
│  expires_at    INTEGER  (now + 2,592,000 sec / 30 days)       │
└───────────────────────────────────────────────────────────────┘

┌───────────────────────────────────────────────────────────────┐
│  TABLE: reset_tokens                                          │
│  ─────────────────────────────────────────────────────────    │
│  id            SERIAL   PRIMARY KEY                           │
│  token         TEXT     UNIQUE  (SHA-256 hash of raw token)   │
│  email         TEXT                                           │
│  created_at    INTEGER                                        │
│  expires_at    INTEGER  (now + 900 sec / 15 min)              │
│  used          BOOLEAN  DEFAULT FALSE                         │
└───────────────────────────────────────────────────────────────┘

┌───────────────────────────────────────────────────────────────┐
│  TABLE: whitelisted_emails                                    │
│  ─────────────────────────────────────────────────────────    │
│  email         TEXT     UNIQUE NOT NULL  (lowercase)          │
│  added_at      INTEGER  (Unix timestamp)                      │
│  added_by      TEXT     (e.g. "admin")                        │
└───────────────────────────────────────────────────────────────┘
```

---

## 5. Security Properties Summary

| Property | Mechanism | Detail |
|---|---|---|
| Access control | Fail-closed whitelist | No access without explicit DB entry in `whitelisted_emails` |
| Admin designation | `ADMIN_EMAIL` env var | Consulted at sign-up only; stored as `is_admin=True` in DB |
| Password storage | bcrypt | `rounds=12` — ~300ms per hash; GPU brute-force resistant |
| Session tokens | `secrets.token_urlsafe(64)` | 512 bits of entropy; cryptographically random |
| Session lifetime | 30-day sliding window | Stored in sessions table; revoked on sign-out or expiry |
| JWT wrapper | HS256, `JWT_SECRET` | Wraps the 512-bit session token for cookie transport |
| Cookie transport | httpOnly, `dc_api_token` | JavaScript cannot read it; Nginx forwards on all API proxies |
| Reset tokens | SHA-256 hashed in DB | Raw token only in email link, never persisted |
| Reset expiry | 15-minute TTL + single-use | `used=True` flag prevents replay |
| Email enumeration | Constant-time response | Same message and dummy bcrypt whether email exists or not |
| Timing attacks | Dummy bcrypt on miss | Invalid emails still run a bcrypt check to normalize latency |
| Post-reset security | All sessions revoked | Forces re-login after password change |
| JWT secret lifecycle | Auto-generated on first startup | `safe_set_key()` writes to `.env`; shared across container restarts |

---

## 6. File Inventory (Auth Layer)

```
src/
├── auth_db.py          ← SQLAlchemy Core schema + init_db()
│                          Tables: users, sessions, reset_tokens, whitelisted_emails
└── auth_service.py     ← AuthService: all business logic + Resend email dispatch

backend/
├── dependencies.py     ← get_current_user() + require_admin() FastAPI deps
└── routers/
    └── auth_router.py  ← POST /api/auth/{sign-up,sign-in,sign-out,forgot,reset}
```

---

## 7. State Machine

```
  [ Browser visits React app ]
          │
          ▼
  ┌────────────────────────┐
  │  Cookie dc_api_token?  │── NO ──► [ Render Login/Register UI ]
  └──────────┬─────────────┘                      │
             │ YES                                 │
             ▼                                     │
  ┌────────────────────────┐               Sign-in / Sign-up
  │  JWT decode + DB check │                       │
  │  verify_session()      │── INVALID ────────────┘
  └──────────┬─────────────┘  (expired / not found)
             │ VALID
             ▼
  ╔══════════════════════╗
  ║  Protected React App ║
  ║  UserRecord in       ║
  ║  React context       ║
  ╚══════════════════════╝
             │
    [ Sign-Out ]
             │
             ├── POST /api/auth/sign-out
             ├── AuthService.sign_out(token) → DELETE session from DB
             └── Frontend clears cookie + redirects to login
```

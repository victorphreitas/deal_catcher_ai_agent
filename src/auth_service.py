"""
Authentication Service — Deal Catcher AI Agent
Handles: sign-up · sign-in · session validation · password recovery
Security: bcrypt (rounds=12) · secrets.token_urlsafe · SHA-256 hashed reset tokens
"""
from __future__ import annotations

import hashlib
import logging
import os
import secrets
import time
from dataclasses import dataclass
from typing import Optional

import bcrypt
import resend
from sqlalchemy import delete, insert, select, update
from sqlalchemy.engine import Engine

from .auth_db import (
    get_engine,
    init_db,
    reset_tokens_table,
    sessions_table,
    users_table,
    whitelisted_emails_table,
)

logger = logging.getLogger(__name__)


# ── Whitelist ─────────────────────────────────────────────────────────────────

def read_whitelist(engine: Engine | None = None) -> list[str]:
    """
    Return the list of authorized emails from the whitelisted_emails DB table.
    All emails are normalized to lowercase. Returns [] on any error.
    """
    resolved = engine or get_engine()
    try:
        with resolved.connect() as conn:
            rows = conn.execute(
                select(whitelisted_emails_table.c.email).order_by(
                    whitelisted_emails_table.c.email
                )
            ).fetchall()
        return [row[0].lower().strip() for row in rows]
    except Exception as exc:
        logger.error("read_whitelist DB error: %s", exc)
        return []


def write_whitelist(
    emails: list[str],
    engine: Engine | None = None,
    added_by: str = "admin",
) -> None:
    """
    Atomically replace the whitelist in the DB.
    Normalizes to lowercase, deduplicates. Old rows are deleted before insert.
    """
    normalized = sorted({e.lower().strip() for e in emails if e.strip()})
    resolved = engine or get_engine()
    now = int(time.time())

    with resolved.begin() as conn:
        conn.execute(delete(whitelisted_emails_table))
        if normalized:
            conn.execute(
                insert(whitelisted_emails_table),
                [
                    {"email": email, "added_at": now, "added_by": added_by}
                    for email in normalized
                ],
            )


# ── Constants ────────────────────────────────────────────────────────────────
SESSION_TTL_SECONDS = 60 * 60 * 24 * 30     # 30 days — refresh on mount extends sliding window
RESET_TTL_SECONDS   = 60 * 15               # 15 minutes
BCRYPT_ROUNDS       = 12
TOKEN_BYTES         = 64                     # 512-bit session token


@dataclass
class UserRecord:
    id: int
    email: str
    created_at: int
    is_active: bool
    is_admin: bool = False


@dataclass
class SessionRecord:
    token: str
    email: str
    expires_at: int


class AuthService:
    """
    All auth operations. Accepts an optional SQLAlchemy Engine;
    if omitted, creates/connects to the default auth.db automatically.
    """

    def __init__(self, engine: Optional[Engine] = None):
        self._engine = engine or init_db()

    # ── Internal helpers ─────────────────────────────────────────────────────

    def _hash_password(self, plaintext: str) -> str:
        return bcrypt.hashpw(plaintext.encode(), bcrypt.gensalt(BCRYPT_ROUNDS)).decode()

    def _verify_password(self, plaintext: str, hashed: str) -> bool:
        try:
            return bcrypt.checkpw(plaintext.encode(), hashed.encode())
        except Exception:
            return False

    def _new_token(self) -> str:
        return secrets.token_urlsafe(TOKEN_BYTES)

    def _now(self) -> int:
        return int(time.time())

    def _get_user_by_email(self, email: str) -> Optional[dict]:
        with self._engine.connect() as conn:
            row = conn.execute(
                select(users_table).where(users_table.c.email == email.lower().strip())
            ).fetchone()
        return dict(row._mapping) if row else None

    # ── Sign-Up ──────────────────────────────────────────────────────────────

    def sign_up(
        self,
        email: str,
        password: str,
        send_welcome: bool = True,
    ) -> tuple[bool, str, Optional[SessionRecord]]:
        """
        Register a new user.
        Returns (success, message, session_record | None).
        """
        email = email.lower().strip()

        if len(password) < 12:
            return False, "Das Passwort muss mindestens 12 Zeichen lang sein.", None

        # ── Whitelist bouncer ─────────────────────────────────────────────────
        whitelist = read_whitelist(engine=self._engine)
        if whitelist and email not in whitelist:
            logger.warning("Blocked registration attempt from unlisted email: %s", email)
            return (
                False,
                "Zugriff verweigert. Diese E-Mail-Adresse ist für diesen privaten Agenten nicht autorisiert. "
                "Bitte kontaktieren Sie Victor für eine Einladung.",
                None,
            )

        # Check duplicate
        if self._get_user_by_email(email):
            return False, "Ein Konto mit dieser E-Mail-Adresse existiert bereits.", None

        pw_hash = self._hash_password(password)
        now = self._now()
        _admin_email = os.getenv("ADMIN_EMAIL", "").lower().strip()
        is_admin_flag = bool(_admin_email) and email == _admin_email

        with self._engine.begin() as conn:
            result = conn.execute(
                insert(users_table).values(
                    email=email,
                    password_hash=pw_hash,
                    created_at=now,
                    is_active=True,
                    is_admin=is_admin_flag,
                )
            )
            user_id = result.inserted_primary_key[0]

        session = self._create_session(user_id, email)

        if send_welcome:
            self._send_welcome_email(email)

        logger.info("New user registered: %s", email)
        return True, "Konto erfolgreich erstellt. Willkommen.", session

    # ── Sign-In ──────────────────────────────────────────────────────────────

    def sign_in(self, email: str, password: str) -> tuple[bool, str, Optional[SessionRecord]]:
        """
        Authenticate a user.
        Returns (success, message, session_record | None).
        Always returns generic error on failure — no enumeration.
        """
        email = email.lower().strip()
        GENERIC_ERR = "Ungültige E-Mail-Adresse oder Passwort."

        user = self._get_user_by_email(email)
        if not user:
            # Run a dummy bcrypt check to defeat timing attacks
            bcrypt.checkpw(b"dummy", bcrypt.hashpw(b"dummy", bcrypt.gensalt(4)))
            return False, GENERIC_ERR, None

        if not user["is_active"]:
            return False, GENERIC_ERR, None

        if not self._verify_password(password, user["password_hash"]):
            return False, GENERIC_ERR, None

        session = self._create_session(user["id"], email)
        logger.info("User signed in: %s", email)
        return True, "Signed in successfully.", session

    def _create_session(self, user_id: int, email: str) -> SessionRecord:
        token = self._new_token()
        now = self._now()
        expires_at = now + SESSION_TTL_SECONDS

        with self._engine.begin() as conn:
            conn.execute(
                insert(sessions_table).values(
                    token=token,
                    user_id=user_id,
                    email=email,
                    created_at=now,
                    expires_at=expires_at,
                )
            )
        return SessionRecord(token=token, email=email, expires_at=expires_at)

    # ── Session Verification ─────────────────────────────────────────────────

    def verify_session(self, token: str) -> Optional[UserRecord]:
        """
        Validate a session token.
        Returns UserRecord if valid and not expired, else None.
        """
        if not token:
            return None
        with self._engine.connect() as conn:
            row = conn.execute(
                select(sessions_table).where(sessions_table.c.token == token)
            ).fetchone()

        if not row:
            return None

        session = dict(row._mapping)
        if self._now() > session["expires_at"]:
            self._revoke_session(token)
            return None

        user = self._get_user_by_email(session["email"])
        if not user or not user["is_active"]:
            return None

        return UserRecord(
            id=user["id"],
            email=user["email"],
            created_at=user["created_at"],
            is_active=user["is_active"],
            is_admin=user.get("is_admin", False),
        )

    def _revoke_session(self, token: str) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                delete(sessions_table).where(sessions_table.c.token == token)
            )

    def sign_out(self, token: str) -> None:
        """Invalidate a session token immediately."""
        self._revoke_session(token)
        logger.info("Session revoked.")

    # ── Password Recovery ────────────────────────────────────────────────────

    def request_password_reset(self, email: str) -> None:
        """
        Initiate password reset.
        ALWAYS returns None — never reveals whether email is registered
        (anti-enumeration defence).
        If email exists, sends a 15-minute reset link via SMTP.
        """
        email = email.lower().strip()
        user = self._get_user_by_email(email)

        if not user:
            # Silently do nothing — caller shows generic confirmation anyway
            return

        # Invalidate any existing reset tokens for this email
        with self._engine.begin() as conn:
            conn.execute(
                delete(reset_tokens_table).where(
                    reset_tokens_table.c.email == email
                )
            )

        raw_token = self._new_token()
        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        now = self._now()
        expires_at = now + RESET_TTL_SECONDS

        with self._engine.begin() as conn:
            conn.execute(
                insert(reset_tokens_table).values(
                    token=token_hash,   # store hash — raw token only ever lives in the email
                    email=email,
                    created_at=now,
                    expires_at=expires_at,
                    used=False,
                )
            )

        self._send_reset_email(email, raw_token)   # send the raw token in the reset link
        logger.info("Password reset requested for: %s", email)

    def complete_password_reset(self, token: str, new_password: str) -> tuple[bool, str]:
        """
        Validate reset token and set new password.
        Token is single-use and expires in 15 minutes.
        """
        if len(new_password) < 12:
            return False, "Das Passwort muss mindestens 12 Zeichen lang sein."

        # Hash the caller-supplied token before any DB interaction so the raw
        # value is never compared directly to what's stored.
        token_hash = hashlib.sha256(token.encode()).hexdigest()

        with self._engine.connect() as conn:
            row = conn.execute(
                select(reset_tokens_table).where(reset_tokens_table.c.token == token_hash)
            ).fetchone()

        if not row:
            return False, "Ungültiger oder abgelaufener Reset-Link. Bitte einen neuen anfordern."

        rt = dict(row._mapping)

        if rt["used"]:
            return False, "Dieser Reset-Link wurde bereits verwendet."

        if self._now() > rt["expires_at"]:
            return False, "Dieser Reset-Link ist abgelaufen. Bitte einen neuen anfordern."

        new_hash = self._hash_password(new_password)

        with self._engine.begin() as conn:
            conn.execute(
                update(users_table)
                .where(users_table.c.email == rt["email"])
                .values(password_hash=new_hash)
            )
            conn.execute(
                update(reset_tokens_table)
                .where(reset_tokens_table.c.token == token_hash)
                .values(used=True)
            )

        # Revoke all existing sessions (force re-login after reset)
        with self._engine.begin() as conn:
            conn.execute(
                delete(sessions_table).where(sessions_table.c.email == rt["email"])
            )

        logger.info("Password reset completed for: %s", rt["email"])
        return True, "Passwort aktualisiert. Bitte mit dem neuen Passwort anmelden."

    # ── Email Dispatch ───────────────────────────────────────────────────────

    def _dispatch(self, to_addr: str, subject: str, html: str) -> None:
        api_key = (os.getenv("RESEND_API_KEY") or "").strip()
        from_addr = (os.getenv("EMAIL_FROM") or "").strip()
        if not api_key:
            logger.warning("RESEND_API_KEY not configured — auth email not sent to %s", to_addr)
            return
        resend.api_key = api_key
        try:
            resend.Emails.send({
                "from": from_addr or "Deal Catcher <onboarding@resend.dev>",
                "to": [to_addr],
                "subject": subject,
                "html": html,
            })
            logger.info("Auth email sent to %s", to_addr)
        except Exception as exc:
            logger.warning("Auth email failed for %s: %s", to_addr, exc)

    def _send_welcome_email(self, email: str) -> None:
        html = f"""
<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<style>
  body{{font-family:'Segoe UI',sans-serif;background:#070b10;margin:0;padding:32px;}}
  .card{{max-width:520px;margin:0 auto;background:#0c1219;border:1px solid rgba(0,212,160,0.2);
         border-radius:12px;padding:36px;}}
  h1{{color:#fff;font-size:1.4rem;font-weight:800;margin:0 0 8px;
      background:linear-gradient(130deg,#fff 30%,#00d4aa);
      -webkit-background-clip:text;-webkit-text-fill-color:transparent;}}
  p{{color:#8895a7;font-size:0.9rem;line-height:1.6;margin:12px 0;}}
  .pill{{display:inline-block;background:rgba(0,212,160,0.1);border:1px solid rgba(0,212,160,0.3);
          color:#00d4aa;border-radius:20px;padding:4px 14px;font-size:0.75rem;font-weight:700;
          letter-spacing:0.06em;margin-bottom:20px;}}
  .footer{{margin-top:28px;padding-top:20px;border-top:1px solid rgba(255,255,255,0.06);
           color:#4e5f72;font-size:0.75rem;}}
</style></head><body>
<div class="card">
  <div class="pill">◈ DEAL CATCHER · ACCESS GRANTED</div>
  <h1>Welcome to Deal Catcher M&A</h1>
  <p>Your account has been created. You now have access to the AI-powered distressed M&A intelligence platform.</p>
  <p>Your session is persistent — you won't need to log in again on this device.</p>
  <div class="footer">
    This is an automated message. Do not reply.<br>
    Deal Catcher AI Agent · Distressed M&amp;A Intelligence
  </div>
</div></body></html>"""
        self._dispatch(email, "◈ Welcome to Deal Catcher M&A", html)

    def _send_reset_email(self, email: str, token: str) -> None:
        # The reset link points to the app with a query param; the app renders the reset form
        base_url = os.getenv("APP_BASE_URL", "http://localhost:5173").rstrip("/")
        reset_link = f"{base_url}/reset-password?token={token}"
        html = f"""
<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<style>
  body{{font-family:'Segoe UI',sans-serif;background:#070b10;margin:0;padding:32px;}}
  .card{{max-width:520px;margin:0 auto;background:#0c1219;border:1px solid rgba(245,158,11,0.2);
         border-radius:12px;padding:36px;}}
  h1{{color:#fff;font-size:1.3rem;font-weight:800;margin:0 0 12px;}}
  p{{color:#8895a7;font-size:0.9rem;line-height:1.6;margin:12px 0;}}
  .btn{{display:inline-block;margin-top:20px;background:linear-gradient(130deg,#00d4aa,#009e7e);
        color:#060d0a;text-decoration:none;font-weight:800;font-size:0.85rem;letter-spacing:0.06em;
        text-transform:uppercase;padding:12px 28px;border-radius:10px;}}
  .expiry{{margin-top:20px;background:rgba(245,158,11,0.08);border:1px solid rgba(245,158,11,0.2);
           border-radius:8px;padding:10px 14px;color:#f59e0b;font-size:0.8rem;}}
  .footer{{margin-top:28px;padding-top:20px;border-top:1px solid rgba(255,255,255,0.06);
           color:#4e5f72;font-size:0.75rem;}}
</style></head><body>
<div class="card">
  <h1>Password Reset Request</h1>
  <p>We received a request to reset the password for your Deal Catcher account.</p>
  <p>Click the button below to set a new password:</p>
  <a href="{reset_link}" class="btn">Reset Password</a>
  <div class="expiry">⏱ This link expires in <strong>15 minutes</strong>. It can only be used once.</div>
  <p style="margin-top:20px;">If you did not request a password reset, you can safely ignore this email.</p>
  <div class="footer">
    This is an automated message. Do not reply.<br>
    Deal Catcher AI Agent · Distressed M&amp;A Intelligence
  </div>
</div></body></html>"""
        self._dispatch(email, "◈ Deal Catcher — Password Reset", html)

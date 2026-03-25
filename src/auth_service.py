"""
Authentication Service — Deal Catcher AI Agent
Handles: sign-up · sign-in · session validation · password recovery
Security: bcrypt (rounds=12) · secrets.token_urlsafe · HMAC-safe comparison
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import smtplib
import socket
import time
from dataclasses import dataclass
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Optional

import bcrypt
from sqlalchemy import delete, insert, select, update
from sqlalchemy.engine import Engine

from .auth_db import init_db, reset_tokens_table, sessions_table, users_table

logger = logging.getLogger(__name__)

# ── Whitelist ─────────────────────────────────────────────────────────────────
_WHITELIST_PATH = Path(__file__).resolve().parent.parent / "data" / "whitelist.json"


def read_whitelist() -> list[str]:
    """
    Return the list of authorized emails from data/whitelist.json.
    All emails are normalized to lowercase. Returns [] if file is absent.
    """
    if not _WHITELIST_PATH.exists():
        return []
    try:
        data = json.loads(_WHITELIST_PATH.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [e.lower().strip() for e in data if isinstance(e, str) and e.strip()]
        return []
    except (json.JSONDecodeError, OSError):
        return []


def write_whitelist(emails: list[str]) -> None:
    """
    Atomically write the whitelist to data/whitelist.json.
    Normalizes to lowercase, deduplicates, and sorts.
    """
    normalized = sorted({e.lower().strip() for e in emails if e.strip()})
    _WHITELIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = _WHITELIST_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(normalized, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_WHITELIST_PATH)


# ── Constants ────────────────────────────────────────────────────────────────
SESSION_TTL_SECONDS = 60 * 60 * 24 * 3650   # 10 years — "remember me forever"
RESET_TTL_SECONDS   = 60 * 15               # 15 minutes
BCRYPT_ROUNDS       = 12
TOKEN_BYTES         = 64                     # 512-bit session token


@dataclass
class UserRecord:
    id: int
    email: str
    created_at: int
    is_active: bool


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

        if not email or "@" not in email:
            return False, "Please enter a valid email address.", None

        if len(password) < 8:
            return False, "Password must be at least 8 characters.", None

        # ── Whitelist bouncer ─────────────────────────────────────────────────
        whitelist = read_whitelist()
        if whitelist and email not in whitelist:
            logger.warning("Blocked registration attempt from unlisted email: %s", email)
            return (
                False,
                "Access Denied. This email is not authorized for this private agent. "
                "Please contact Victor for an invitation.",
                None,
            )

        # Check duplicate
        if self._get_user_by_email(email):
            return False, "An account with this email already exists.", None

        pw_hash = self._hash_password(password)
        now = self._now()

        with self._engine.begin() as conn:
            result = conn.execute(
                insert(users_table).values(
                    email=email,
                    password_hash=pw_hash,
                    created_at=now,
                    is_active=True,
                )
            )
            user_id = result.inserted_primary_key[0]

        session = self._create_session(user_id, email)

        if send_welcome:
            self._send_welcome_email(email)

        logger.info("New user registered: %s", email)
        return True, "Account created successfully. Welcome.", session

    # ── Sign-In ──────────────────────────────────────────────────────────────

    def sign_in(self, email: str, password: str) -> tuple[bool, str, Optional[SessionRecord]]:
        """
        Authenticate a user.
        Returns (success, message, session_record | None).
        Always returns generic error on failure — no enumeration.
        """
        email = email.lower().strip()
        GENERIC_ERR = "Invalid email or password."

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

        token = self._new_token()
        now = self._now()
        expires_at = now + RESET_TTL_SECONDS

        with self._engine.begin() as conn:
            conn.execute(
                insert(reset_tokens_table).values(
                    token=token,
                    email=email,
                    created_at=now,
                    expires_at=expires_at,
                    used=False,
                )
            )

        self._send_reset_email(email, token)
        logger.info("Password reset requested for: %s", email)

    def complete_password_reset(self, token: str, new_password: str) -> tuple[bool, str]:
        """
        Validate reset token and set new password.
        Token is single-use and expires in 15 minutes.
        """
        if len(new_password) < 8:
            return False, "Password must be at least 8 characters."

        with self._engine.connect() as conn:
            row = conn.execute(
                select(reset_tokens_table).where(reset_tokens_table.c.token == token)
            ).fetchone()

        if not row:
            return False, "Invalid or expired reset link. Please request a new one."

        rt = dict(row._mapping)

        if rt["used"]:
            return False, "This reset link has already been used."

        if self._now() > rt["expires_at"]:
            return False, "This reset link has expired. Please request a new one."

        new_hash = self._hash_password(new_password)

        with self._engine.begin() as conn:
            conn.execute(
                update(users_table)
                .where(users_table.c.email == rt["email"])
                .values(password_hash=new_hash)
            )
            conn.execute(
                update(reset_tokens_table)
                .where(reset_tokens_table.c.token == token)
                .values(used=True)
            )

        # Revoke all existing sessions (force re-login after reset)
        with self._engine.begin() as conn:
            conn.execute(
                delete(sessions_table).where(sessions_table.c.email == rt["email"])
            )

        logger.info("Password reset completed for: %s", rt["email"])
        return True, "Password updated. Please sign in with your new password."

    # ── Email Dispatch ───────────────────────────────────────────────────────

    def _smtp_config(self) -> dict:
        return {
            "host":     os.getenv("SMTP_HOST", "smtp.gmail.com").strip(),
            "port":     int(os.getenv("SMTP_PORT", "587") or "587"),
            "user":     (os.getenv("SMTP_USER") or "").strip(),
            "password": (os.getenv("SMTP_PASSWORD") or "").strip(),
            "from_":    (os.getenv("EMAIL_FROM") or os.getenv("SMTP_USER") or "").strip(),
        }

    def _dispatch(self, to_addr: str, subject: str, html: str) -> None:
        cfg = self._smtp_config()
        if not cfg["user"] or not cfg["password"]:
            logger.warning("SMTP not configured — auth email not sent to %s", to_addr)
            return
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"]    = cfg["from_"]
        msg["To"]      = to_addr
        msg.attach(MIMEText(html, "html", "utf-8"))
        try:
            ipv4 = socket.getaddrinfo(cfg["host"], cfg["port"], socket.AF_INET)[0][4][0]
            with smtplib.SMTP(ipv4, cfg["port"]) as s:
                s.starttls()
                s.login(cfg["user"], cfg["password"])
                s.sendmail(cfg["from_"], [to_addr], msg.as_string())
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
        base_url = os.getenv("APP_BASE_URL", "http://localhost:8501").rstrip("/")
        reset_link = f"{base_url}/?reset_token={token}"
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

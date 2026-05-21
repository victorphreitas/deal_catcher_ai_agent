"""
Backend configuration — reads from project-root .env via pydantic-settings.

Split into two logical groups:
  • Runtime secrets  — API keys and infrastructure credentials, loaded once at startup.
  • User config      — scan parameters the UI can read/write at runtime via the config API.
                       These are also present here as defaults/types, but the config router
                       always reads them live from os.getenv() so PATCH changes are immediately
                       visible without a server restart.
"""
from __future__ import annotations

from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolved once — backend/ is one level below project root.
_ENV_PATH: Path = Path(__file__).resolve().parent.parent / ".env"

# Populate os.environ from .env so that all os.getenv() calls in
# config_service and the routers see the current values immediately.
# pydantic-settings stores values internally but does NOT write os.environ;
# load_dotenv() bridges that gap, mirroring what app.py and main.py do.
load_dotenv(_ENV_PATH, override=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_ENV_PATH),
        env_file_encoding="utf-8",
        # Extra env vars (legacy flags, comments, etc.) are allowed and ignored.
        extra="allow",
        # .env keys are always uppercase; pydantic field names are lowercase.
        case_sensitive=False,
    )

    # ── Admin ─────────────────────────────────────────────────────────────────
    # validate_default=True ensures the validator fires even when ADMIN_EMAIL
    # is absent from .env and the field would silently fall back to "".
    admin_email: str = Field(default="", validate_default=True)

    # ── LLM providers ────────────────────────────────────────────────────────
    google_api_key: str = ""
    openai_api_key: str = ""
    hugging_face_hub_token: str = ""
    use_open_source_llm: bool = False

    # ── OpenRegister ─────────────────────────────────────────────────────────
    openregister_api_key: str = ""

    # ── Email / Resend ───────────────────────────────────────────────────────
    resend_api_key: str = ""
    email_from: str = ""

    # ── User-configurable scan parameters ────────────────────────────────────
    # These are the fields the UI reads and writes; defaults mirror app.py.
    target_keywords: str = ""
    search_batch_size: Annotated[int, Field(ge=1, le=100)] = 10
    max_net_income_eur: Annotated[int, Field(ge=0)] = 1_000_000

    # ── User-configurable outreach parameters ────────────────────────────────
    generate_outreach_drafts: bool = False
    outreach_min_score: Annotated[int, Field(ge=0, le=100)] = 50
    max_outreach_drafts: Annotated[int, Field(ge=0)] = 70
    outreach_draft_language: str = "de"

    # ── User-configurable report delivery ────────────────────────────────────
    send_email: bool = False
    email_to: str = ""

    # ── PostgreSQL ───────────────────────────────────────────────────────────
    database_url: str = ""  # postgresql://user:password@host:5432/dbname

    # ── JWT ───────────────────────────────────────────────────────────────────
    jwt_secret: str = ""   # auto-generated on first startup if blank

    # ── Application ──────────────────────────────────────────────────────────
    app_base_url: str = "https://agent.dealcatcherai.com"
    # "development" → sandbox mode (outreach emails re-routed to admin inbox)
    # "production"  → emails sent to real recipients
    environment: str = Field(default="development")

    @field_validator("admin_email")
    @classmethod
    def _require_admin_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not v or "@" not in v:
            raise ValueError(
                "ADMIN_EMAIL must be set in .env and must be a valid email address.\n"
                "Example: ADMIN_EMAIL=admin@yourdomain.com"
            )
        return v

    @field_validator("environment")
    @classmethod
    def _validate_environment(cls, v: str) -> str:
        v = v.strip().lower()
        return v if v in ("development", "production") else "development"

    @field_validator("outreach_draft_language")
    @classmethod
    def _validate_language(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in ("de", "en"):
            return "de"
        return v

    @field_validator("max_outreach_drafts", mode="before")
    @classmethod
    def _strip_quotes(cls, v: object) -> object:
        # .env may contain MAX_OUTREACH_DRAFTS='40' (with quotes) — strip them.
        if isinstance(v, str):
            return v.strip("'\"").strip()
        return v


# Module-level singleton — used for secrets that do not change at runtime.
# Do NOT use this object to read user-configurable scan parameters; those
# must be read via os.getenv() so live PATCH changes are visible immediately.
settings = Settings()


# Env-file path exported so config_service can write to the correct file.
ENV_PATH: Path = _ENV_PATH

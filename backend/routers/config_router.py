"""
Config router — GET /api/config · PATCH /api/config

Exposes only the user-configurable scan parameters (those the Streamlit UI
previously read from os.getenv() and wrote via safe_set_key()).  Secrets
(API keys, RESEND_API_KEY, etc.) are never returned or accepted here.

Auth: GET requires any authenticated user; PATCH requires admin.
"""
from __future__ import annotations

from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator

from backend.dependencies import get_current_user, require_admin
from backend.services.config_service import (
    read_env_bool,
    read_env_int,
    read_env_str,
    write_config,
)
from src.auth_service import UserRecord

router = APIRouter(tags=["config"])


# ── Response schema ───────────────────────────────────────────────────────────

class ConfigResponse(BaseModel):
    """All user-configurable scan parameters as currently stored in .env."""

    # Tab 1 — Market & Targets
    target_keywords: str
    search_batch_size: int
    max_net_income_eur: int

    # Tab 2 — Outreach Engine
    generate_outreach_drafts: bool
    outreach_min_score: int
    max_outreach_drafts: int
    outreach_draft_language: Literal["de", "en"]

    # Tab 3 — Report Delivery
    send_email: bool
    email_to: str
    email_min_crisis_score: int
    report_language: Literal["de", "en"]


# ── Update schema ─────────────────────────────────────────────────────────────

class ConfigUpdate(BaseModel):
    """Partial update — only provided fields are written to .env.

    Validation mirrors the bounds enforced by Streamlit widgets in app.py:
      - search_batch_size: 5–30 (slider range)
      - max_net_income_eur: 0–10 000 000 (number_input range)
      - outreach_min_score: 0–100 (slider range)
    """

    target_keywords: Optional[str] = None
    search_batch_size: Optional[Annotated[int, Field(ge=5, le=30)]] = None
    max_net_income_eur: Optional[Annotated[int, Field(ge=0, le=10_000_000)]] = None

    generate_outreach_drafts: Optional[bool] = None
    outreach_min_score: Optional[Annotated[int, Field(ge=0, le=100)]] = None
    max_outreach_drafts: Optional[Annotated[int, Field(ge=0, le=500)]] = None
    outreach_draft_language: Optional[Literal["de", "en"]] = None

    send_email: Optional[bool] = None
    email_to: Optional[str] = None
    email_min_crisis_score: Optional[Annotated[int, Field(ge=0, le=100)]] = None
    report_language: Optional[Literal["de", "en"]] = None

    @field_validator("email_to")
    @classmethod
    def _validate_email_to(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v = v.strip()
        if v and "@" not in v:
            raise ValueError("email_to must be a valid email address or empty string.")
        return v

    @field_validator("target_keywords")
    @classmethod
    def _normalise_keywords(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        # Trim whitespace around each comma-separated keyword.
        cleaned = ", ".join(k.strip() for k in v.split(",") if k.strip())
        return cleaned


# ── ENV key map ──────────────────────────────────────────────────────────────
# Maps ConfigUpdate field names → .env variable names.
# Explicit mapping avoids silently writing wrong keys if field names ever change.
_FIELD_TO_ENV: dict[str, str] = {
    "target_keywords":        "TARGET_KEYWORDS",
    "search_batch_size":      "SEARCH_BATCH_SIZE",
    "max_net_income_eur":     "MAX_NET_INCOME_EUR",
    "generate_outreach_drafts": "GENERATE_OUTREACH_DRAFTS",
    "outreach_min_score":     "OUTREACH_MIN_SCORE",
    "max_outreach_drafts":    "MAX_OUTREACH_DRAFTS",
    "outreach_draft_language": "OUTREACH_DRAFT_LANGUAGE",
    "send_email":             "SEND_EMAIL",
    "email_to":               "EMAIL_TO",
    "email_min_crisis_score": "EMAIL_MIN_CRISIS_SCORE",
    "report_language":        "REPORT_LANGUAGE",
}


def _read_current_config() -> ConfigResponse:
    """Read all user-configurable values live from os.getenv().

    Always uses os.getenv() — not the cached settings singleton — so PATCH
    changes are visible immediately without a server restart.
    Defaults are identical to those in app.py.
    """
    return ConfigResponse(
        target_keywords=read_env_str("TARGET_KEYWORDS", ""),
        search_batch_size=read_env_int("SEARCH_BATCH_SIZE", 10),
        max_net_income_eur=read_env_int("MAX_NET_INCOME_EUR", 1_000_000),
        generate_outreach_drafts=read_env_bool("GENERATE_OUTREACH_DRAFTS", False),
        outreach_min_score=read_env_int("OUTREACH_MIN_SCORE", 50),
        max_outreach_drafts=read_env_int("MAX_OUTREACH_DRAFTS", 70),
        outreach_draft_language=read_env_str("OUTREACH_DRAFT_LANGUAGE", "de"),  # type: ignore[arg-type]
        send_email=read_env_bool("SEND_EMAIL", False),
        email_to=read_env_str("EMAIL_TO", ""),
        email_min_crisis_score=read_env_int("EMAIL_MIN_CRISIS_SCORE", 30),
        report_language=read_env_str("REPORT_LANGUAGE", "de"),  # type: ignore[arg-type]
    )


# ── Routes ───────────────────────────────────────────────────────────────────

@router.get(
    "/config",
    response_model=ConfigResponse,
    summary="Read current scan configuration",
)
async def get_config(
    _user: UserRecord = Depends(get_current_user),
) -> ConfigResponse:
    """Return all user-configurable parameters as currently stored in .env.

    Reads live from os.environ so values updated by PATCH are immediately
    reflected without a server restart.
    """
    return _read_current_config()


@router.patch(
    "/config",
    response_model=ConfigResponse,
    summary="Update scan configuration",
    status_code=status.HTTP_200_OK,
)
async def patch_config(
    update: ConfigUpdate,
    _admin: UserRecord = Depends(require_admin),
) -> ConfigResponse:
    """Partially update scan configuration (admin only).

    Only fields explicitly provided in the request body are written to .env.
    Omitted fields are left unchanged.  Returns the full config after applying
    the update so the client does not need a second GET.
    """
    # Build a {ENV_KEY: python_value} dict of only the provided fields.
    provided: dict[str, object] = {
        _FIELD_TO_ENV[field]: value
        for field, value in update.model_dump(exclude_none=True).items()
        if field in _FIELD_TO_ENV
    }

    if not provided:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No valid config fields provided.",
        )

    try:
        write_config(provided)
    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to write configuration: {exc}",
        ) from exc

    return _read_current_config()

"""
Admin router — management endpoints for the Infrastructure Control Center.

Route protection:
  • GET  /api/credits/status    — any authenticated user (used by ConfigPanel credit guard)
  • All  /api/admin/*           — require_admin only

Endpoints:
  GET   /api/credits/status      credit exhaustion check
  GET   /api/admin/infra         API provider meta + rate limits
  GET   /api/admin/credits       full credit ledger with computed fields
  PATCH /api/admin/credits       calibrate total_credits + manual_offset
  GET   /api/admin/whitelist     list of authorized signup emails (DB-backed)
  PUT   /api/admin/whitelist     replace entire whitelist (DB-backed)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import engine as _db_engine, get_db
from backend.dependencies import get_current_user, require_admin
from backend.services.etl_service import process_north_data_csv
from src.api_meta import last_seen_age, rate_status, read_credit_ledger, read_meta
from src.auth_service import UserRecord, read_whitelist, write_whitelist

router = APIRouter(tags=["admin"])

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_LEDGER_PATH  = _PROJECT_ROOT / "data" / "credit_ledger.json"


# ── Schemas ───────────────────────────────────────────────────────────────────

class CreditStatus(BaseModel):
    """Minimal credit summary returned to all authenticated users."""
    total_credits: int
    credits_used: int
    credits_remaining: int
    used_pct: float
    exhausted: bool


class CreditLedger(BaseModel):
    """Full credit ledger — admin only."""
    total_credits: int
    manual_offset: int
    tracked_used: int
    credits_used: int
    credits_remaining: int
    used_pct: float
    exhausted: bool


class CreditCalibration(BaseModel):
    total_credits: int = Field(ge=0, le=500_000)
    manual_offset: int = Field(ge=0, le=500_000)


class InfraStatus(BaseModel):
    provider: str
    api_base_url: str
    last_endpoint: Optional[str] = None
    http_status: Optional[int] = None
    last_updated_iso: Optional[str] = None
    last_seen_age: str
    rate_status_label: str
    rate_status_color: str
    rate_limit_total: Optional[int] = None
    rate_limit_remaining: Optional[int] = None
    raw_headers: Optional[dict[str, str]] = None


class WhitelistResponse(BaseModel):
    emails: list[str]
    count: int


class WhitelistUpdate(BaseModel):
    emails: list[str]


class IngestionResult(BaseModel):
    rows_ingested: int
    rows_skipped: int
    unmapped_columns: list[str]


# ── Helpers ───────────────────────────────────────────────────────────────────

def _build_credit_ledger() -> CreditLedger:
    ledger = read_credit_ledger()
    return CreditLedger(
        total_credits=ledger["total_credits"],
        manual_offset=ledger["manual_offset"],
        tracked_used=ledger["tracked_used"],
        credits_used=ledger["credits_used"],
        credits_remaining=ledger["credits_remaining"],
        used_pct=ledger["used_pct"],
        exhausted=ledger["total_credits"] > 0 and ledger["credits_remaining"] <= 0,
    )


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get(
    "/credits/status",
    response_model=CreditStatus,
    summary="Credit exhaustion check — available to all authenticated users",
)
async def credits_status(
    _user: UserRecord = Depends(get_current_user),
) -> CreditStatus:
    """
    Lightweight check used by ConfigPanel to gate the Start Scan button.
    Returns exhausted=True only when a credit plan is configured AND
    credits_remaining has hit zero — mirrors the legacy Streamlit guard.
    """
    ledger = read_credit_ledger()
    return CreditStatus(
        total_credits=ledger["total_credits"],
        credits_used=ledger["credits_used"],
        credits_remaining=ledger["credits_remaining"],
        used_pct=ledger["used_pct"],
        exhausted=ledger["total_credits"] > 0 and ledger["credits_remaining"] <= 0,
    )


@router.get(
    "/admin/infra",
    response_model=InfraStatus,
    summary="API provider meta and rate limits",
)
async def get_infra(
    _admin: UserRecord = Depends(require_admin),
) -> InfraStatus:
    meta = read_meta()
    label, color = rate_status(meta)
    age = last_seen_age(meta)

    raw = meta.get("_raw_headers")
    # Redact the session cookie value — it has already expired but no need to
    # expose it through the admin panel.
    if isinstance(raw, dict) and "set-cookie" in raw:
        raw = {k: ("[redacted]" if k == "set-cookie" else v) for k, v in raw.items()}

    return InfraStatus(
        provider="OpenRegister.de",
        api_base_url=meta.get("api_base_url", ""),
        last_endpoint=meta.get("last_endpoint"),
        http_status=meta.get("http_status"),
        last_updated_iso=meta.get("last_updated_iso"),
        last_seen_age=age,
        rate_status_label=label,
        rate_status_color=color,
        rate_limit_total=meta.get("rate_limit_total"),
        rate_limit_remaining=meta.get("rate_limit_remaining"),
        raw_headers=raw,
    )


@router.get(
    "/admin/credits",
    response_model=CreditLedger,
    summary="Full credit ledger with computed fields",
)
async def get_credits(
    _admin: UserRecord = Depends(require_admin),
) -> CreditLedger:
    return _build_credit_ledger()


@router.patch(
    "/admin/credits",
    response_model=CreditLedger,
    status_code=status.HTTP_200_OK,
    summary="Calibrate credit ledger — update total plan and prior spend",
)
async def patch_credits(
    body: CreditCalibration,
    _admin: UserRecord = Depends(require_admin),
) -> CreditLedger:
    """
    Update total_credits (monthly plan) and manual_offset (credits spent
    before local tracking began).  tracked_used is preserved unchanged.
    Writes atomically via a .tmp → replace strategy.
    """
    try:
        raw = json.loads(_LEDGER_PATH.read_text(encoding="utf-8")) if _LEDGER_PATH.exists() else {}
    except (json.JSONDecodeError, OSError):
        raw = {}

    raw["total_credits"] = body.total_credits
    raw["manual_offset"] = body.manual_offset

    tmp = _LEDGER_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_LEDGER_PATH)

    return _build_credit_ledger()


@router.get(
    "/admin/whitelist",
    response_model=WhitelistResponse,
    summary="Get authorized signup email whitelist",
)
async def get_whitelist(
    _admin: UserRecord = Depends(require_admin),
) -> WhitelistResponse:
    emails = read_whitelist(engine=_db_engine)
    return WhitelistResponse(emails=emails, count=len(emails))


@router.put(
    "/admin/whitelist",
    response_model=WhitelistResponse,
    status_code=status.HTTP_200_OK,
    summary="Replace the authorized signup email whitelist",
)
async def put_whitelist(
    body: WhitelistUpdate,
    _admin: UserRecord = Depends(require_admin),
) -> WhitelistResponse:
    """
    Replaces the entire whitelist.  write_whitelist() normalises to lowercase,
    deduplicates, and sorts before persisting — identical to the legacy form.
    """
    write_whitelist(body.emails, engine=_db_engine, added_by=_admin.email)
    emails = read_whitelist(engine=_db_engine)
    return WhitelistResponse(emails=emails, count=len(emails))


@router.post(
    "/admin/upload-north-data",
    response_model=IngestionResult,
    status_code=status.HTTP_200_OK,
    summary="Ingest a North Data CSV into the company database",
)
async def upload_north_data(
    file: UploadFile = File(..., description="North Data export CSV file"),
    _admin: UserRecord = Depends(require_admin),
    db: Session = Depends(get_db),
) -> IngestionResult:
    """
    Accepts a North Data CSV upload and bulk-upserts rows into
    north_data_companies via SHA-256 row_hash deduplication.

    Re-uploading the same CSV is safe — existing rows are updated in-place.
    Rows without a company Name are skipped and counted in rows_skipped.
    """
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Nur .csv-Dateien sind zulässig.",
        )

    contents = await file.read()
    if not contents:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Die hochgeladene Datei ist leer.",
        )

    result = process_north_data_csv(
        file_bytes=contents,
        filename=file.filename,
        db=db,
    )

    if result.error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=result.error,
        )

    return IngestionResult(
        rows_ingested=result.rows_ingested,
        rows_skipped=result.rows_skipped,
        unmapped_columns=result.unmapped_columns,
    )

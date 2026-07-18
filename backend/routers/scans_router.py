"""
Scans router — POST /api/scans · GET /api/scans/{scan_id}/stream

POST creates a scan job, starts it as a FastAPI BackgroundTask, and returns
immediately with a scan_id + stream URL.  The client then opens an SSE
connection to the stream endpoint to receive real-time progress events.

Auth: both endpoints require a valid dc_api_token cookie (Phase A.2).
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from backend.config import settings
from backend.dependencies import get_current_user
from backend.services.event_bus import event_bus
from backend.services.north_data_search import run_north_data_search
from backend.services.scan_runner import run_scan_task
from src.api_meta import read_credit_ledger
from src.auth_service import UserRecord

router = APIRouter(tags=["scans"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class ScanConfig(BaseModel):
    """
    Optional per-scan overrides.  Omit any field to use the current .env value.
    Useful for one-off scans with different batch size or keywords without
    permanently changing the persisted config.
    """
    # ── Data source routing ───────────────────────────────────────────────────
    data_source: Literal['open_register', 'north_data'] = 'open_register'

    # ── Open Register fields ──────────────────────────────────────────────────
    search_batch_size: Optional[int] = Field(default=None, ge=1, le=100)
    target_keywords: Optional[str] = None
    max_net_income_eur: Optional[int] = Field(default=None, ge=0)
    generate_outreach_drafts: Optional[bool] = None
    outreach_min_score: Optional[int] = Field(default=None, ge=0, le=100)
    max_outreach_drafts: Optional[int] = Field(default=None, ge=0)
    outreach_draft_language: Optional[str] = None
    send_email: Optional[bool] = None
    email_to: Optional[str] = None
    email_min_crisis_score: Optional[int] = Field(default=None, ge=0, le=100)
    report_language: Optional[Literal['de', 'en']] = None
    page: Optional[int] = Field(default=None, ge=1)

    # ── Open Register API filter fields ──────────────────────────────────────
    or_company_status: Optional[Literal['active', 'liquidation', 'any']] = None
    or_distress_only: Optional[bool] = None
    or_min_revenue: Optional[float] = Field(default=None, ge=0)
    or_legal_form: Optional[str] = None
    or_founded_before: Optional[int] = Field(default=None, ge=1800, le=2100)
    or_liquidation_after: Optional[str] = None

    # ── North Data filter fields ──────────────────────────────────────────────
    nd_min_revenue: Optional[float] = Field(default=None, ge=0)
    nd_max_revenue: Optional[float] = Field(default=None, ge=0)
    nd_location_city: Optional[str] = None
    nd_industry_segment: Optional[str] = None
    nd_keyword_subject: Optional[str] = None
    nd_company_status: Optional[str] = None
    nd_legal_form: Optional[str] = None
    nd_founded_before: Optional[int] = Field(default=None, ge=1800, le=2100)
    nd_distress_only: Optional[bool] = None
    nd_output_format: Optional[Literal['narrative', 'json_strict']] = None

    # ── North Data Phase 1 — newly exposed DB columns ─────────────────────────
    nd_min_total_assets: Optional[float] = Field(default=None, ge=0)
    nd_max_total_assets: Optional[float] = Field(default=None, ge=0)
    nd_min_employees: Optional[int] = Field(default=None, ge=0)
    nd_max_employees: Optional[int] = Field(default=None, ge=0)
    nd_min_base_capital: Optional[float] = Field(default=None, ge=0)
    nd_max_base_capital: Optional[float] = Field(default=None, ge=0)
    # NACE code prefix match on industry_code column (e.g. "47." → all retail)
    nd_industry_prefix: Optional[str] = None
    # CAGR thresholds — stored as plain percentage numbers (e.g. -15.3 = -15.3%).
    nd_min_revenue_cagr: Optional[float] = None
    nd_min_earnings_cagr: Optional[float] = None
    # ── North Data Distress Core — Golden Metrics ──────────────────────────────
    # Direct earnings range filter on earnings_eur_y0
    nd_min_earnings: Optional[float] = None
    nd_max_earnings: Optional[float] = None
    # Equity filter — set nd_max_equity_eur=0 to surface §19 InsO (negative equity) companies
    nd_max_equity_eur: Optional[float] = None
    # Real estate — tangible recovery asset; set a minimum to ensure collateral floor
    nd_min_real_estate_eur: Optional[float] = Field(default=None, ge=0)
    # CAGR upper/lower bounds using pre-computed North Data columns (plain % values)
    nd_max_earnings_cagr_pct: Optional[float] = None   # e.g. -5 = only companies declining ≥5%
    nd_min_revenue_cagr_pct: Optional[float] = None    # e.g. -20 = at least -20% revenue CAGR

    # ── North Data Outreach — mirrors the Open Register outreach parameters ────
    nd_generate_outreach: Optional[bool] = None
    nd_outreach_language: Optional[Literal['de', 'en']] = None
    nd_min_crisis_score_for_outreach: Optional[int] = Field(default=None, ge=0, le=100)
    nd_max_outreach_drafts: Optional[int] = Field(default=None, ge=0)

    @field_validator("or_liquidation_after")
    @classmethod
    def _validate_or_liquidation_after(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        try:
            datetime.fromisoformat(value[:10])
        except ValueError:
            raise ValueError("Invalid date format. Expected YYYY-MM-DD")
        return value


class ScanCreatedResponse(BaseModel):
    scan_id: str
    stream_url: str


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post(
    "/scans",
    response_model=ScanCreatedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start a new M&A scan",
)
async def create_scan(
    background_tasks: BackgroundTasks,
    config: ScanConfig | None = None,
    user: UserRecord = Depends(get_current_user),
) -> ScanCreatedResponse:
    """
    Kick off a scan in the background.  Returns immediately with a scan_id.
    Connect to GET /api/scans/{scan_id}/stream to receive SSE progress events.

    The response also carries an X-Scan-ID header for clients that inspect headers
    before reading the body (e.g. Axios interceptors).
    """
    config = config or ScanConfig()

    # Reject ambiguous delivery config up-front rather than silently falling
    # back to the .env default — the UI must always supply an explicit address.
    if config.send_email and not (config.email_to or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Empfänger-E-Mail ist erforderlich, wenn E-Mail-Bericht aktiviert ist.",
        )

    # Credit check applies only to the Open Register pipeline (external API calls).
    if config.data_source == 'open_register':
        ledger = read_credit_ledger()
        if ledger["total_credits"] > 0 and ledger["credits_remaining"] <= 0:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail="Kreditkontingent erschöpft. Bitte Administrator um Erhöhung des Limits.",
            )

    scan_id = str(uuid4())
    config_dict = config.model_dump(exclude_none=True)

    # Allocate the queue BEFORE scheduling the background task so the first
    # emit() from the task never finds a missing queue.
    event_bus.create(scan_id)

    if config.data_source == 'north_data':
        background_tasks.add_task(run_north_data_search, scan_id, config_dict, settings.admin_email)
    else:
        background_tasks.add_task(run_scan_task, scan_id, config_dict)

    return ScanCreatedResponse(
        scan_id=scan_id,
        stream_url=f"/api/scans/{scan_id}/stream",
    )


@router.get(
    "/scans/{scan_id}/stream",
    summary="Stream scan events (Server-Sent Events)",
)
async def stream_scan(
    scan_id: str,
    user: UserRecord = Depends(get_current_user),
) -> StreamingResponse:
    """
    Subscribe to real-time scan events via SSE.

    Event types emitted by the scan runner:
      • step             — progress message
      • company_fetched  — a company was retrieved from API or cache
      • company_skipped  — a company was skipped (no financials)
      • company_analyzed — LLM analysis complete (full result payload)
      • email_sent       — executive report dispatched
      • done             — scan finished (total count, page)
      • error            — unrecoverable error

    Clients should handle a missing / already-expired scan_id gracefully:
    the stream will immediately emit an error event and close.
    """
    return StreamingResponse(
        event_bus.subscribe(scan_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",   # tell Nginx not to buffer SSE
            "Connection": "keep-alive",
        },
    )

"""
Reports router — POST /api/reports/send-curated

Lets a signed-in user hand-pick a subset of already-analyzed companies
(from the current dashboard view) and instantly email them as a
"manually curated" executive report, bypassing the per-scan
"Bericht per E-Mail nach Abschluss" toggle entirely.

Analyzed company results are never persisted server-side (see
scan_runner.py / north_data_search.py — results only ever live in-memory
during a scan and are streamed to the browser via SSE), so this endpoint
takes the full company objects from the client rather than re-resolving
IDs against a database.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from backend.dependencies import get_current_user
from backend.limiter import limiter
from src.auth_service import UserRecord
from src.email_service import send_executive_report

router = APIRouter(prefix="/reports", tags=["reports"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class CuratedCompanyPayload(BaseModel):
    """
    Mirrors the frontend's CompanyResult shape (the exact object shape
    received over the company_analyzed SSE event). Only the fields the
    email template actually renders are declared here — the frontend
    sends more (rank, provider, diagnosis_*, ratio_overview, distress-core
    fields, ...) and Pydantic silently drops what isn't declared.
    """
    company_id: str
    name: str
    score: int
    category: str
    executive_summary: str = ""
    top_warning_signals: list[str] = []
    last_year_net_income_eur: Optional[float] = None
    is_profit_hidden: bool = False
    address_formatted: str = ""
    management_names: list[str] = []
    email: Optional[str] = None
    website: Optional[str] = None
    linkedin_url: Optional[str] = None
    outreach_draft: str = ""


class SendCuratedReportRequest(BaseModel):
    email_to: str
    language: Literal["de", "en"] = "de"
    companies: list[CuratedCompanyPayload] = Field(min_length=1)


class SendCuratedReportResponse(BaseModel):
    sent: bool
    count: int


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post(
    "/send-curated",
    response_model=SendCuratedReportResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Email a manually selected subset of companies as a curated report",
)
@limiter.limit("10/minute")
async def send_curated_report(
    request: Request,
    payload: SendCuratedReportRequest,
    user: UserRecord = Depends(get_current_user),
) -> SendCuratedReportResponse:
    email_to = payload.email_to.strip()
    if not email_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Empfänger-E-Mail ist erforderlich.",
        )

    # email_service reads `company_name` via getattr(); the frontend's field
    # is `name`. Adapt with SimpleNamespace — same trick north_data_search.py
    # uses to feed dict rows into the same duck-typed email builder.
    objs = [
        SimpleNamespace(company_name=c.name, **c.model_dump(exclude={"name"}))
        for c in payload.companies
    ]

    try:
        await run_in_threadpool(
            send_executive_report,
            objs,
            email_to,
            language=payload.language,
            is_curated=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))

    return SendCuratedReportResponse(sent=True, count=len(objs))

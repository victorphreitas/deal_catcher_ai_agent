"""
Scan runner — business logic extracted from main.py.

run_scan_task() is a sync function designed to run as a FastAPI BackgroundTask,
which executes it in a thread-pool executor. All blocking I/O (OpenRegister API,
LLM calls) is intentionally left synchronous — threading handles concurrency here.

All print() statements from main.py are replaced with event_bus.emit() calls so
the SSE endpoint can stream progress to the React frontend.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from src.api_client import OpenRegisterClient, map_api_response_to_company_raw
from src.calculator import compute_summary
from src.llm_brain import analyze_company, _build_llm_chain
from src.models import CompanyRaw
from backend.services.event_bus import event_bus

logger = logging.getLogger(__name__)

# Project root — backend/services/ → backend/ → project root
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SEARCH_STATE_PATH = _PROJECT_ROOT / "search_state.json"


# ── Pagination state (mirrors main.py) ───────────────────────────────────────

def _get_last_page() -> int:
    if not _SEARCH_STATE_PATH.exists():
        return 0
    try:
        data = json.loads(_SEARCH_STATE_PATH.read_text(encoding="utf-8"))
        return int(data.get("last_page_processed", 0))
    except (json.JSONDecodeError, OSError, TypeError, ValueError):
        return 0


def _save_last_page(page: int) -> None:
    _SEARCH_STATE_PATH.write_text(
        json.dumps({"last_page_processed": page}, indent=2),
        encoding="utf-8",
    )


# ── Config helpers (mirrors main.py helpers) ──────────────────────────────────

def _read_int_env(key: str, default: int) -> int:
    raw = (os.getenv(key) or "").strip().strip("'\"")
    try:
        return int(raw) if raw else default
    except (ValueError, TypeError):
        return default


def _read_bool_env(key: str, default: bool) -> bool:
    raw = (os.getenv(key) or "").strip().lower()
    if not raw:
        return default
    return raw in ("true", "1", "yes")


def _format_net_income_eur(value: float | None) -> str:
    if value is None:
        return "Nicht ausgewiesen"
    s = f"{value:,.2f}"
    sign = "-" if s.startswith("-") else ""
    if sign:
        s = s[1:]
    whole, _, dec = s.partition(".")
    return f"€ {sign}{whole.replace(',', '.')},{dec}"


def _parse_date(value: str | None) -> date | None:
    """Parses an ISO-ish date string (YYYY-MM-DD, optionally with time) into a date. None if unparseable."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)[:10]).date()
    except (ValueError, TypeError):
        return None


def _apply_post_scrape_filters(companies: list[CompanyRaw], config: dict) -> list[CompanyRaw]:
    """
    Post-scrape, pre-LLM filter gate for the Open Register pipeline.

    Applied after financials are fetched but before compute_summary / LLM calls,
    so credit-expensive API hits are not wasted on companies that would be
    discarded anyway by the user's targeting criteria.

    Rules (missing field → benefit of the doubt → company passes):
      or_legal_form    — config value is matched as a case-insensitive substring
                         of company.legal_form; e.g. "GmbH" matches "GmbH & Co. KG"
      or_founded_before — companies with a known founded_year strictly greater
                          than this value are dropped
      or_liquidation_after — companies with a known liquidation_date strictly
                          before this value (parsed as date) are dropped
    """
    legal_form_filter: str | None = (config.get("or_legal_form") or "").strip().lower() or None
    founded_before: int | None = config.get("or_founded_before")
    liquidation_after: date | None = _parse_date(config.get("or_liquidation_after"))

    if legal_form_filter is None and founded_before is None and liquidation_after is None:
        return companies

    passed: list[CompanyRaw] = []
    for company in companies:
        if legal_form_filter is not None:
            lf = (getattr(company, "legal_form", None) or "").lower()
            if lf and legal_form_filter not in lf:
                continue

        if founded_before is not None:
            fy = getattr(company, "founded_year", None)
            if fy is not None and fy > founded_before:
                continue

        if liquidation_after is not None:
            ld = _parse_date(getattr(company, "liquidation_date", None))
            if ld is not None and ld < liquidation_after:
                continue

        passed.append(company)

    return passed


# ── Entry point ───────────────────────────────────────────────────────────────

def run_scan_task(scan_id: str, config: dict) -> None:
    """
    Execute a full M&A scan and push SSE events to the EventBus.

    config keys (all optional — fall back to live .env values):
      search_batch_size, target_keywords, max_net_income_eur,
      generate_outreach_drafts, outreach_min_score, max_outreach_drafts,
      outreach_draft_language, send_email, email_to, page
    """
    def emit(event_type: str, data: dict) -> None:
        event_bus.emit(scan_id, event_type, data)

    try:
        # ── 1. Init client ────────────────────────────────────────────────────
        emit("step", {"message": "OpenRegister-Client und Cache werden initialisiert..."})
        client = OpenRegisterClient()
        emit("step", {"message": "Client bereit."})

        # ── 2. Resolve config ─────────────────────────────────────────────────
        search_batch_size: int = config.get("search_batch_size") or _read_int_env("SEARCH_BATCH_SIZE", 10)
        search_batch_size = max(1, search_batch_size)
        output_fmt: str = config.get("nd_output_format") or "narrative"

        kw_override: str | None = config.get("target_keywords")
        if kw_override is not None:
            keywords = [k.strip() for k in kw_override.split(",") if k.strip()]
        else:
            raw_kw = (os.getenv("TARGET_KEYWORDS") or "").strip()
            keywords = [k.strip() for k in raw_kw.split(",") if k.strip()] if raw_kw else []

        current_page: int = int(config.get("page") or (_get_last_page() + 1))

        sector_label = ", ".join(keywords) if keywords else "General (no keyword filter)"
        emit("step", {
            "message": f"Suche wird gestartet: Seite {current_page}, Batch {search_batch_size}",
            "page": current_page,
            "batch_size": search_batch_size,
            "sector": sector_label,
        })

        # ── 3. Search ─────────────────────────────────────────────────────────
        or_filters = {
            "or_company_status":     config.get("or_company_status"),
            "or_distress_only":      config.get("or_distress_only"),
            "or_max_net_income_eur": config.get("max_net_income_eur"),
            "or_min_revenue":        config.get("or_min_revenue"),
        }
        search_results = client.search_target_companies(
            page=current_page, per_page=search_batch_size, filters=or_filters, keywords=keywords
        )
        emit("step", {
            "message": f"{len(search_results)} Ergebnis(se) auf Seite {current_page} gefunden.",
            "count": len(search_results),
            "page": current_page,
        })

        if not search_results:
            _save_last_page(0)
            emit("done", {
                "total": 0,
                "page": current_page,
                "message": "Keine Ergebnisse für diese Seite. Paginierung zurückgesetzt.",
            })
            return

        _save_last_page(current_page)

        # ── 4. Fetch financials ───────────────────────────────────────────────
        companies = []
        total_search = len(search_results)

        for i, item in enumerate(search_results, 1):
            company_id = item.get("id") or item.get("company_id") or ""
            if not company_id:
                continue

            name_raw = item.get("name") or company_id
            if isinstance(name_raw, dict):
                name_raw = name_raw.get("name") or name_raw.get("value") or company_id
            name_preview = str(name_raw)

            data, from_cache = client.get_company_financials(company_id)

            if data is None:
                emit("company_skipped", {
                    "index": i,
                    "total": total_search,
                    "company_id": company_id,
                    "name": name_preview,
                    "reason": "Keine Details oder Finanzkennzahlen.",
                })
                continue

            raw = map_api_response_to_company_raw(company_id, data)
            if raw is None:
                emit("company_skipped", {
                    "index": i,
                    "total": total_search,
                    "company_id": company_id,
                    "name": name_preview,
                    "reason": "Antwort enthält keine gültigen Bilanzdaten.",
                })
                continue

            emit("company_fetched", {
                "index": i,
                "total": total_search,
                "company_id": company_id,
                "name": name_preview,
                "from_cache": from_cache,
            })
            companies.append(raw)

        emit("step", {"message": f"{len(companies)} Unternehmen mit gültiger Bilanz geladen."})

        # ── 4b. Post-scrape filter gate ───────────────────────────────────────
        pre_filter_count = len(companies)
        companies = _apply_post_scrape_filters(companies, config)
        dropped = pre_filter_count - len(companies)
        if dropped > 0:
            emit("step", {
                "message": (
                    f"Filtergate: {pre_filter_count} gescrapt → "
                    f"{len(companies)} bestanden, {dropped} verworfen "
                    f"(Rechtsform / Gründungsjahr)."
                ),
                "scraped": pre_filter_count,
                "passed": len(companies),
                "dropped": dropped,
            })

        if not companies:
            emit("done", {
                "total": 0,
                "page": current_page,
                "message": "Alle Unternehmen durch Nachfilterung entfernt.",
            })
            return

        # ── 5. Crisis Score ───────────────────────────────────────────────────
        emit("step", {"message": "Krisenindex wird berechnet (deterministisch, nur Bilanzdaten)..."})
        summaries = [compute_summary(c) for c in companies]
        emit("step", {"message": "Bewertungen berechnet."})

        # ── 6. LLM init ───────────────────────────────────────────────────────
        emit("step", {"message": "LLM-Kaskade wird initialisiert (Gemini → OpenAI → Mock)..."})
        try:
            chain = _build_llm_chain()
        except Exception as exc:
            emit("error", {"message": f"LLM-Initialisierung fehlgeschlagen: {exc}"})
            return
        emit("step", {"message": "LLM bereit."})

        # ── 7. Outreach config ────────────────────────────────────────────────
        generate_drafts: bool = (
            config["generate_outreach_drafts"]
            if "generate_outreach_drafts" in config
            else _read_bool_env("GENERATE_OUTREACH_DRAFTS", False)
        )
        outreach_min_score: int = (
            config.get("outreach_min_score")
            or _read_int_env("OUTREACH_MIN_SCORE", 50)
        )
        max_outreach_drafts: int = (
            config.get("max_outreach_drafts")
            or _read_int_env("MAX_OUTREACH_DRAFTS", 70)
        )
        outreach_language: str = (
            config.get("outreach_draft_language")
            or (os.getenv("OUTREACH_DRAFT_LANGUAGE") or "de").strip().lower()
            or "de"
        )
        report_language: str = (
            config.get("report_language")
            or (os.getenv("REPORT_LANGUAGE") or "de").strip().lower()
            or "de"
        )

        if generate_drafts:
            emit("step", {
                "message": (
                    f"Anschreiben-Entwürfe aktiviert — "
                    f"Krisenindex ≥ {outreach_min_score}, max {max_outreach_drafts}, "
                    f"Sprache: {outreach_language}"
                )
            })

        # ── 8. LLM analysis ───────────────────────────────────────────────────
        results = []
        outreach_drafts_count = 0

        for i, summary in enumerate(summaries, 1):
            emit("step", {
                "message": f"Analyse [{i}/{len(summaries)}] {summary.name} "
                           f"(Krisenindex {summary.crisis_score} — {summary.crisis_category})..."
            })

            company = companies[i - 1] if (i - 1) < len(companies) else None

            ni = getattr(company, "net_income_eur", None) if company else None
            if ni is None and company and company.financials:
                ni = getattr(company.financials[-1], "net_income", None)
            is_profit_hidden = ni is None

            request_outreach = (
                generate_drafts
                and summary.crisis_score >= outreach_min_score
                and outreach_drafts_count < max_outreach_drafts
            )

            management_names = (
                list(getattr(company, "management_names", None) or []) if company else []
            )
            publications = (
                list(getattr(company, "publications", None) or []) if company else []
            )

            try:
                result = analyze_company(
                    summary,
                    chain=chain,
                    request_outreach_draft=request_outreach,
                    outreach_draft_language=outreach_language,
                    report_language=report_language,
                    management_names=management_names,
                    is_profit_hidden=is_profit_hidden,
                    publications=publications,
                    output_format=output_fmt,
                )
            except Exception as exc:
                logger.exception("LLM analysis failed for %s: %s", summary.name, exc)
                emit("step", {"message": f"⚠ LLM-Analyse fehlgeschlagen für {summary.name}: {exc}"})
                continue

            result.last_year_net_income_eur = ni
            result.is_profit_hidden = is_profit_hidden

            if request_outreach and result.outreach_draft:
                outreach_drafts_count += 1
            elif request_outreach:
                emit("step", {"message": f"⚠ Outreach-Entwurf fehlgeschlagen für {result.company_name} — LLM gab keinen Text zurück."})

            results.append(result)

        # ── 9. Sort & emit results ────────────────────────────────────────────
        results.sort(key=lambda r: r.score, reverse=True)

        for rank, r in enumerate(results, 1):
            ni_val = getattr(r, "last_year_net_income_eur", None)
            emit("company_analyzed", {
                "rank": rank,
                "company_id": r.company_id,
                "name": r.company_name,
                "score": r.score,
                "category": r.category,
                "provider": r.provider,
                "executive_summary": r.executive_summary,
                "top_warning_signals": r.top_warning_signals,
                "diagnosis_solvency": r.diagnosis_solvency,
                "diagnosis_liquidity": r.diagnosis_liquidity,
                "diagnosis_refinancing": r.diagnosis_refinancing,
                "diagnosis_working_capital": r.diagnosis_working_capital,
                "diagnosis_balance_sheet_quality": r.diagnosis_balance_sheet_quality,
                "data_gaps": r.data_gaps,
                "next_review_steps": r.next_review_steps,
                "ratio_overview": r.ratio_overview,
                "last_year_net_income_eur": ni_val,
                "last_year_net_income_formatted": _format_net_income_eur(ni_val),
                "is_profit_hidden": getattr(r, "is_profit_hidden", False),
                "address_formatted": r.address_formatted,
                "management_names": r.management_names,
                "email": r.email,
                "website": r.website,
                "linkedin_url": r.linkedin_url,
                "liquidation_date": r.liquidation_date,
                "has_outreach_draft": bool(r.outreach_draft),
                "outreach_draft": r.outreach_draft or "",
            })

        # ── 10. Email dispatch ────────────────────────────────────────────────
        send_email: bool = (
            config["send_email"]
            if "send_email" in config
            else _read_bool_env("SEND_EMAIL", False)
        )
        email_to: str = (
            config.get("email_to")
            or os.getenv("EMAIL_TO", "").strip()
        )

        if send_email and email_to:
            email_min_score: int = (
                config["email_min_crisis_score"]
                if "email_min_crisis_score" in config and config["email_min_crisis_score"] is not None
                else _read_int_env("EMAIL_MIN_CRISIS_SCORE", 30)
            )
            max_net_income_eur: int = (
                config.get("max_net_income_eur")
                or _read_int_env("MAX_NET_INCOME_EUR", 1_000_000)
            )
            filtered = [
                r for r in results
                if r.score >= email_min_score
                and (
                    r.last_year_net_income_eur is None
                    or r.last_year_net_income_eur <= max_net_income_eur
                )
            ]
            if filtered:
                try:
                    from src.email_service import send_executive_report
                    send_executive_report(filtered, email_to, language=report_language)
                    emit("email_sent", {"recipient": email_to, "count": len(filtered)})
                except Exception as exc:
                    logger.warning("Email failed for scan %s: %s", scan_id, exc)
                    emit("step", {"message": f"E-Mail-Versand fehlgeschlagen: {exc}"})
            else:
                emit("step", {
                    "message": f"E-Mail nicht gesendet: keine Unternehmen erfüllen die Kriterien (Krisenindex ≥ {email_min_score} & Jahresergebnis-Filter)."
                })

        # ── 11. Done ──────────────────────────────────────────────────────────
        emit("done", {"total": len(results), "page": current_page})

    except Exception as exc:
        logger.exception("Scan %s failed", scan_id)
        event_bus.emit(scan_id, "error", {"message": str(exc)})

    finally:
        event_bus.close(scan_id)

#!/usr/bin/env python3
"""
Deal Catcher AI Agent — Cérebro (Distressed M&A, apenas Balanço).
Busca empresas na API OpenRegister (com cache local), calcula o Crisis Score (0–100)
de forma determinística em Python e usa o LLM apenas para redigir o relatório executivo.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SEARCH_STATE_PATH = ROOT / "search_state.json"

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api_client import OpenRegisterClient, map_api_response_to_company_raw, _get_search_batch_size, _get_target_keywords
from src.calculator import compute_summary
from src.llm_brain import analyze_company, _build_llm_chain


def _get_last_page() -> int:
    """Lê last_page_processed do search_state.json. Retorna 0 se arquivo não existir ou for inválido."""
    if not SEARCH_STATE_PATH.exists():
        return 0
    try:
        with open(SEARCH_STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return int(data.get("last_page_processed", 0))
    except (json.JSONDecodeError, OSError, TypeError, ValueError):
        return 0


def _save_last_page(page: int) -> None:
    """Persiste last_page_processed no search_state.json."""
    with open(SEARCH_STATE_PATH, "w", encoding="utf-8") as f:
        json.dump({"last_page_processed": page}, f, indent=2)


def _get_outreach_config() -> tuple[bool, int, int, str]:
    """
    Lê configurações de outreach do .env.
    Retorna (generate_drafts, min_score, max_drafts, language).
    """
    generate = os.getenv("GENERATE_OUTREACH_DRAFTS", "false").strip().lower() in ("true", "1", "yes")
    try:
        min_score = int(os.getenv("OUTREACH_MIN_SCORE", "50").strip() or "50")
    except (ValueError, TypeError):
        min_score = 50
    try:
        max_drafts = int(os.getenv("MAX_OUTREACH_DRAFTS", "70").strip() or "70")
    except (ValueError, TypeError):
        max_drafts = 70
    language = (os.getenv("OUTREACH_DRAFT_LANGUAGE", "de").strip() or "de").lower()
    return generate, min_score, max_drafts, language


def _format_net_income_eur(value: float | None) -> str:
    """Formata Net Income em EUR (separador de milhares, vírgula decimal). Ex: € -1.500.000,00"""
    if value is None:
        return "Nicht ausgewiesen"
    s = f"{value:,.2f}"
    sign = "-" if s.startswith("-") else ""
    if sign:
        s = s[1:]
    whole, _, dec = s.partition(".")
    whole_eur = whole.replace(",", ".")
    return f"€ {sign}{whole_eur},{dec}"


def main() -> None:
    print("Initializing OpenRegister client and cache...")
    client = OpenRegisterClient()
    print("  → Client and cache ready.\n")

    search_batch_size = _get_search_batch_size()
    target_keywords = _get_target_keywords()
    current_page = _get_last_page() + 1
    print(f"🚀 Starting search: Page {current_page} (Batch Size: {search_batch_size})")
    if target_keywords:
        print(f"🔍 Sector: {target_keywords} (Net Income <= 1M EUR)")
    else:
        print(f"🔍 General search (Net Income <= 1M EUR)")
    search_results = client.search_target_companies(page=current_page, per_page=search_batch_size)
    print(f"  → {len(search_results)} search result(s).\n")

    if len(search_results) == 0:
        _save_last_page(0)
        print("⚠️ No results for this page. Pagination state reset to 0 (next run will start at page 1).\n")
        print("\n" + "=" * 80)
        return
    _save_last_page(current_page)

    companies = []
    for i, item in enumerate(search_results, 1):
        company_id = item.get("id") or item.get("company_id") or ""
        if not company_id:
            continue
        name_preview = item.get("name") or company_id
        if isinstance(name_preview, dict):
            name_preview = name_preview.get("name") or name_preview.get("value") or company_id
        data, from_cache = client.get_company_financials(company_id)
        source = "[CACHE]" if from_cache else "[API]"
        print(f"  [{i}] {name_preview} ({company_id}) {source}")
        if data is None:
            print(f"      → Details not found or no indicators; skipping.")
            continue
        raw = map_api_response_to_company_raw(company_id, data)
        if raw is None:
            print(f"      → Response without valid financials; skipping.")
            continue
        companies.append(raw)

    print(f"\n  → {len(companies)} companies loaded (with valid balance sheet).\n")

    print("Computing Crisis Score (0–100) by algorithm — balance sheet only...")
    summaries = [compute_summary(c) for c in companies]
    print("  → Summaries and scores computed.\n")

    print("Initializing LLM...")
    try:
        chain = _build_llm_chain()
    except Exception as e:
        print(f"Error loading model: {e}")
        print("Tip: set the token in .env (HUGGING_FACE_HUB_TOKEN). See docs/HUGGINGFACE_LOGIN.md.")
        raise

    print("Drafting executive report per company (LLM = analyst; score set by Python)...\n")
    generate_drafts, outreach_min_score, max_outreach_drafts, outreach_language = _get_outreach_config()
    if generate_drafts:
        print(f"📧 Outreach drafts: enabled (Score >= {outreach_min_score}, max {max_outreach_drafts}, language: {outreach_language})\n")
    results = []
    outreach_drafts_count = 0
    for i, summary in enumerate(summaries, 1):
        print(f"  [{i}/{len(summaries)}] {summary.name} (Score {summary.crisis_score} — {summary.crisis_category})...")
        company = companies[i - 1] if (i - 1) < len(companies) else None
        is_profit_hidden = False
        if company:
            ni = getattr(company, "net_income_eur", None)
            if ni is None and company.financials:
                ni = getattr(company.financials[-1], "net_income", None)
            is_profit_hidden = ni is None
        request_outreach = (
            generate_drafts
            and summary.crisis_score >= outreach_min_score
            and outreach_drafts_count < max_outreach_drafts
        )
        print(f"DEBUG Outreach: {summary.name} | Score: {summary.crisis_score} | Min Required: {outreach_min_score} | Generating: {request_outreach}")
        management_names = list(getattr(company, "management_names", None) or []) if company else []
        result = analyze_company(
            summary,
            chain=chain,
            request_outreach_draft=request_outreach,
            outreach_draft_language=outreach_language,
            management_names=management_names,
            is_profit_hidden=is_profit_hidden,
        )
        result.last_year_net_income_eur = (
            getattr(company, "net_income_eur", None)
            if company
            else None
        )
        if result.last_year_net_income_eur is None and company and company.financials:
            result.last_year_net_income_eur = getattr(company.financials[-1], "net_income", None)
        result.is_profit_hidden = is_profit_hidden
        if getattr(result, "outreach_draft", None):
            outreach_drafts_count += 1
            print(f"Outreach Draft successfully attached to {result.company_name}")
        elif request_outreach:
            print(f"ERROR: LLM failed to generate draft for {result.company_name} (requested but draft is empty or missing)")
        results.append(result)

    # Ordenar: maior score = maior crise (Acute Crisis primeiro)
    results.sort(key=lambda r: r.score, reverse=True)

    companies_by_id = {c.company_id: c for c in companies}

    print("\n" + "=" * 80)
    print("FINAL RANKING — Crisis Score (balance sheet only) + Executive Report")
    print("=" * 80)
    for rank, r in enumerate(results, 1):
        print(f"\n  #{rank}  {r.company_name} ({r.company_id})")
        print(f"       Score: {r.score}/100 — {r.category}")
        company = companies_by_id.get(r.company_id)
        ni = getattr(r, "last_year_net_income_eur", None) or (
            getattr(company.financials[-1], "net_income", None)
            if company and company.financials else None
        )
        if getattr(r, "is_profit_hidden", False):
            print("\033[1;33m       💰 Profit/Loss: [PROTECTED - Manual check recommended via Unternehmensregister]\033[0m")
        else:
            print(f"       💰 Net Income (last year): {_format_net_income_eur(ni)}")
        if r.provider:
            print(f"       Provider: {r.provider}")
        print(f"       Summary: {r.executive_summary}")
        if r.top_warning_signals:
            print("       Warning signals:")
            for s in r.top_warning_signals:
                print(f"         - {s}")
        if r.ratio_overview:
            print("       Ratio Overview (t, t-1, t-2):")
            for line in r.ratio_overview.strip().split("\n"):
                print(f"         {line}")
        print("       Diagnosis:")
        print(f"         Solvency: {r.diagnosis_solvency}")
        print(f"         Liquidity: {r.diagnosis_liquidity}")
        print(f"         Refinancing: {r.diagnosis_refinancing}")
        print(f"         Working capital: {r.diagnosis_working_capital}")
        print(f"         Balance sheet quality: {r.diagnosis_balance_sheet_quality}")
        if r.data_gaps:
            print(f"       Gaps: {r.data_gaps}")
        if r.next_review_steps:
            print(f"       Next steps: {r.next_review_steps}")
    print("\n" + "=" * 80)

    # Envio do relatório executivo por e-mail (SMTP Gmail) — apenas alvos Distressed M&A
    recipient = os.getenv("EMAIL_TO", "").strip()
    if recipient and os.getenv("SEND_EMAIL", "").lower() in ("true", "1", "yes"):
        companies_by_id = {c.company_id: c for c in companies}
        NET_INCOME_MAX_EUR = int(os.getenv("MAX_NET_INCOME_EUR", "1000000").strip() or "1000000")
        filtered_for_email = [
            r for r in results
            if r.score >= 30
            and (r.last_year_net_income_eur is None or r.last_year_net_income_eur <= NET_INCOME_MAX_EUR)
        ]

        if not filtered_for_email:
            print("⚠️ Email was not sent: No companies meet the criteria (Score >= 30 & Net Income <= 1M EUR).")
        else:
            try:
                from src.email_service import send_executive_report
                send_executive_report(filtered_for_email, recipient)
                print("📧 Executive report sent successfully to " + recipient)
            except Exception as e:
                print("📧 Email send failed: " + str(e))

    print("\n" + "=" * 80)


if __name__ == "__main__":
    main()

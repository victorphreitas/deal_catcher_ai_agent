"""
Motor de cálculo baseado APENAS no Balanço Patrimonial (HGB/IFRS).
Calcula o Crisis Score (0–100) de forma determinística e monta o resumo para o LLM.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .models import CompanyRaw, YearlyFinancials


# Categorias do cliente
CRISIS_CATEGORIES = {
    (0, 29): "Stable",
    (30, 49): "Strained",
    (50, 69): "At Risk",
    (70, 100): "Acute Crisis",
}


def _category_from_score(score: int) -> str:
    for (lo, hi), name in CRISIS_CATEGORIES.items():
        if lo <= score <= hi:
            return name
    return "Stable" if score < 30 else "Acute Crisis"


def calculate_crisis_score(financials_history: list[YearlyFinancials]) -> tuple[int, str]:
    """
    Calcula o Crisis Score (0–100) e a categoria com base APENAS no balanço patrimonial.
    Blocos: 1 Solvency/Equity (0–35), 2 Liquidity (0–30), 3 Refinancing/Maturity (0–20),
    4 Working Capital (0–10), 5 Balance Sheet Quality (0–5); auto-escalação e categorização.
    """
    years = sorted(financials_history, key=lambda x: x.year)
    if not years:
        return 0, "Stable"
    last = years[-1]
    prev = years[-2] if len(years) >= 2 else None

    total = 0

    # --- Bloco 1: Solvency/Equity (máx 35 + 10 bônus) ---
    equity_ratio_pct: float = 0.0
    if last.Bilanzsumme and last.Bilanzsumme > 0:
        equity_ratio_pct = (last.Eigenkapital / last.Bilanzsumme) * 100
    if equity_ratio_pct <= 0:
        total += 35
    elif equity_ratio_pct <= 10:
        total += 25
    elif equity_ratio_pct <= 20:
        total += 15
    # Erosão: Eigenkapital caiu 2 anos consecutivos
    erosion = False
    if len(years) >= 3:
        e0, e1, e2 = years[-3].Eigenkapital, years[-2].Eigenkapital, years[-1].Eigenkapital
        if e1 < e0 and e2 < e1:
            erosion = True
    if erosion:
        total += 10

    # --- Bloco 2: Liquidity (máx 30 pts, limite 30) ---
    kv = last.Kurzfristige_Verbindlichkeiten
    block2 = 0
    if kv > 0:
        current_ratio = last.Umlaufvermoegen / kv
        if current_ratio < 1.0:
            block2 += 15
        nwc = last.Umlaufvermoegen - kv
        if nwc < 0:
            block2 += 10
        quick_ratio = (last.Umlaufvermoegen - last.Vorraete) / kv
        if quick_ratio < 0.8:
            block2 += 10
        if last.Kassenbestand is not None:
            cash_ratio = last.Kassenbestand / kv
            if cash_ratio < 0.2:
                block2 += 5
    block2 = min(block2, 30)
    total += block2

    # --- Bloco 3: Refinancing/Maturity Risk only (máx 20) ---
    block3 = 0
    if prev is not None:
        denom = prev.Verbindlichkeiten + prev.Rueckstellungen
        if denom and denom > 0:
            share_st_prev = prev.Kurzfristige_Verbindlichkeiten / denom
        else:
            share_st_prev = 0.0
        denom_last = last.Verbindlichkeiten + last.Rueckstellungen
        if denom_last and denom_last > 0:
            share_st = last.Kurzfristige_Verbindlichkeiten / denom_last
            if share_st > 0.5 and share_st > share_st_prev:
                block3 += 10
        # Short-term liabilities sharply increasing (e.g. two consecutive years)
        kv_rising = False
        if len(years) >= 3:
            kv0, kv1, kv2 = (
                years[-3].Kurzfristige_Verbindlichkeiten,
                years[-2].Kurzfristige_Verbindlichkeiten,
                years[-1].Kurzfristige_Verbindlichkeiten,
            )
            if kv1 > kv0 and kv2 > kv1:
                kv_rising = True
        elif len(years) >= 2 and last.Kurzfristige_Verbindlichkeiten > prev.Kurzfristige_Verbindlichkeiten:
            kv_rising = True
        if kv_rising:
            block3 += 10
        block3 = min(block3, 20)
    total += block3

    # --- Bloco 4: Working Capital Red Flags (máx 10) ---
    block4 = 0
    if prev is not None:
        if last.Forderungen_LuL > prev.Forderungen_LuL:
            block4 += 5
        if last.Vorraete > prev.Vorraete:
            block4 += 5
        if last.Verbindlichkeiten_LuL > prev.Verbindlichkeiten_LuL:
            block4 += 5
        block4 = min(block4, 10)
    total += block4

    # --- Bloco 5: Balance Sheet Quality (máx 5) ---
    block5 = 0
    if last.Bilanzsumme and last.Bilanzsumme > 0:
        intangibles_share = last.Immaterielle_Vermoegensgegenstaende / last.Bilanzsumme
        if intangibles_share > 0.2 and equity_ratio_pct < 20:
            block5 += 3
    total += block5

    # --- Regra de auto-escalação ---
    if equity_ratio_pct <= 0 and kv > 0:
        current_ratio = last.Umlaufvermoegen / kv
        nwc = last.Umlaufvermoegen - kv
        if current_ratio < 1.0 or nwc < 0:
            total = max(total, 70)

    score = min(100, total)
    category = _category_from_score(score)
    return score, category


@dataclass
class CompanyFinancialSummary:
    """Resumo por empresa: score e categoria calculados pelo Python + tabela e narrative para o LLM."""
    company_id: str
    name: str
    industry: str
    crisis_score: int = 0
    crisis_category: str = "Stable"
    metrics_text: str = ""
    history_table: str = ""
    ratio_overview: str = ""
    narrative: str = ""
    data_gaps_note: str = ""
    # Contato e gestão (repasse do CompanyRaw para o e-mail)
    address_formatted: str = ""
    management_names: list[str] = field(default_factory=list)
    email: Optional[str] = None
    website: Optional[str] = None
    linkedin_url: Optional[str] = None


def compute_summary(company: CompanyRaw) -> CompanyFinancialSummary:
    """
    Calcula o crisis score (determinístico) e monta o resumo com métricas e tabela histórica
    para o LLM redigir o relatório executivo (sem inventar nota).
    """
    years = sorted(company.financials, key=lambda x: x.year)
    summary = CompanyFinancialSummary(
        company_id=company.company_id,
        name=company.name,
        industry=company.industry,
        address_formatted=getattr(company, "address_formatted", "") or "",
        management_names=getattr(company, "management_names", None) or [],
        email=getattr(company, "email", None),
        website=getattr(company, "website", None),
        linkedin_url=getattr(company, "linkedin_url", None),
    )
    if not years:
        return summary

    score, category = calculate_crisis_score(years)
    summary.crisis_score = score
    summary.crisis_category = category

    last = years[-1]
    prev = years[-2] if len(years) >= 2 else None
    metrics_lines = []
    kv = last.Kurzfristige_Verbindlichkeiten
    if last.Bilanzsumme and last.Bilanzsumme > 0:
        eq_ratio = (last.Eigenkapital / last.Bilanzsumme) * 100
        metrics_lines.append(f"Equity Ratio (Eigenkapital/Bilanzsumme): {eq_ratio:.1f}%")
    if kv > 0:
        metrics_lines.append(f"Current Ratio (Umlaufvermoegen/Kurzfristige_Verbindlichkeiten): {last.Umlaufvermoegen / kv:.2f}")
        nwc = last.Umlaufvermoegen - kv
        metrics_lines.append(f"NWC (Umlaufvermoegen - Kurzfristige_Verbindlichkeiten): {nwc:,.0f}")
        quick = (last.Umlaufvermoegen - last.Vorraete) / kv
        metrics_lines.append(f"Quick Ratio: {quick:.2f}")
        if last.Kassenbestand is not None:
            metrics_lines.append(f"Cash Ratio (Kassenbestand/KV): {last.Kassenbestand / kv:.2f}")
        else:
            metrics_lines.append("Cash Ratio: Kassenbestand nulo (não calculado)")
    summary.metrics_text = "\n".join(metrics_lines)

    # Tabela histórica (valores do balanço)
    header = "Year | Bilanzsumme | Eigenkapital | Umlaufvermoegen | Kurzfristige_Verbindlichkeiten | Verbindlichkeiten_LuL | Forderungen_LuL | Kassenbestand"
    rows = [header]
    for y in years:
        k = y.Kassenbestand if y.Kassenbestand is not None else "n/a"
        rows.append(
            f"{y.year} | {y.Bilanzsumme:,.0f} | {y.Eigenkapital:,.0f} | {y.Umlaufvermoegen:,.0f} | {y.Kurzfristige_Verbindlichkeiten:,.0f} | {y.Verbindlichkeiten_LuL:,.0f} | {y.Forderungen_LuL:,.0f} | {k}"
        )
    summary.history_table = "\n".join(rows)

    # Ratio overview (t, t-1, t-2)
    years_for_ratios = years[-3:] if len(years) >= 3 else years
    ro_header = "Year | Equity% | Current | Quick | NWC | Cash | Share_ST"
    ro_rows = [ro_header]
    for y in years_for_ratios:
        eq_pct = (y.Eigenkapital / y.Bilanzsumme * 100) if y.Bilanzsumme and y.Bilanzsumme > 0 else 0.0
        kv_y = y.Kurzfristige_Verbindlichkeiten
        current = (y.Umlaufvermoegen / kv_y) if kv_y and kv_y > 0 else 0.0
        quick = ((y.Umlaufvermoegen - y.Vorraete) / kv_y) if kv_y and kv_y > 0 else 0.0
        nwc = y.Umlaufvermoegen - kv_y if kv_y else 0.0
        cash = (y.Kassenbestand / kv_y) if (y.Kassenbestand is not None and kv_y and kv_y > 0) else None
        denom = y.Verbindlichkeiten + y.Rueckstellungen
        share_st = (y.Kurzfristige_Verbindlichkeiten / denom) if denom and denom > 0 else 0.0
        cash_str = f"{cash:.2f}" if cash is not None else "n/a"
        ro_rows.append(
            f"{y.year} | {eq_pct:.1f} | {current:.2f} | {quick:.2f} | {nwc:,.0f} | {cash_str} | {share_st:.2f}"
        )
    summary.ratio_overview = "\n".join(ro_rows)

    data_gaps = []
    for y in years:
        if y.Kassenbestand is None:
            data_gaps.append(f"Kassenbestand ausente em {y.year}")
    summary.data_gaps_note = "; ".join(data_gaps) if data_gaps else "Nenhuma"

    summary.narrative = _build_narrative(summary, years)
    return summary


def _build_narrative(summary: CompanyFinancialSummary, years: list[YearlyFinancials]) -> str:
    """Texto para o LLM: score e categoria já calculados + métricas + tabela (LLM só redige relatório)."""
    lines = [
        f"Empresa: {summary.name} ({summary.company_id})",
        f"Indústria: {summary.industry}",
        "",
        f"CRISE (calculado pelo algoritmo, apenas balanço):",
        f"  Score: {summary.crisis_score}/100",
        f"  Categoria: {summary.crisis_category}",
        "",
        "Métricas (último ano):",
        summary.metrics_text,
        "",
        "Histórico do balanço (tabela):",
        summary.history_table,
        "",
        "Ratio Overview (t, t-1, t-2):",
        summary.ratio_overview,
        "",
        f"Lacunas de dados: {summary.data_gaps_note}",
    ]
    return "\n".join(lines)

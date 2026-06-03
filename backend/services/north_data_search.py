"""
North Data DB search service — dual-pipeline counterpart to scan_runner.py.

run_north_data_search() is dispatched as a FastAPI BackgroundTask. It queries
north_data_companies with dynamic SQLAlchemy filters, normalizes every row into
the CompanyResult SSE shape that CompanyCard expects, and streams events through
the shared EventBus — identical wire format to the Open Register pipeline.

Cache-miss path:
  0 results → emit informational step events + fire admin alert email via Resend
  requesting the North Data CSV for the user's exact filter parameters.
"""
from __future__ import annotations

import json
import logging
import os
import re
import urllib.parse
from datetime import datetime, timezone

import resend
from sqlalchemy import func, or_, select

from backend.database import SessionLocal
from backend.models.north_data import NorthDataCompany
from backend.services.event_bus import event_bus
from src.llm_brain import ReportGenerator

logger = logging.getLogger(__name__)

PAGE_SIZE = 50   # rows per page — controls both LIMIT and pagination math

# ── Bundesland lookup: first 2 digits of German PLZ → Federal State ──────────
# Heuristic — some border prefixes overlap; dominant state is used.
_POSTAL_PREFIX_TO_BUNDESLAND: dict[str, str] = {
    "01": "Sachsen",               "02": "Sachsen",
    "03": "Brandenburg",           "04": "Sachsen",
    "06": "Sachsen-Anhalt",        "07": "Thüringen",
    "08": "Sachsen",               "09": "Sachsen",
    "10": "Berlin",                "11": "Berlin",
    "12": "Berlin",                "13": "Berlin",
    "14": "Brandenburg",           "15": "Brandenburg",
    "16": "Brandenburg",           "17": "Mecklenburg-Vorpommern",
    "18": "Mecklenburg-Vorpommern","19": "Mecklenburg-Vorpommern",
    "20": "Hamburg",               "21": "Hamburg",
    "22": "Hamburg",               "23": "Schleswig-Holstein",
    "24": "Schleswig-Holstein",    "25": "Schleswig-Holstein",
    "26": "Niedersachsen",         "27": "Niedersachsen",
    "28": "Bremen",                "29": "Niedersachsen",
    "30": "Niedersachsen",         "31": "Niedersachsen",
    "32": "Nordrhein-Westfalen",   "33": "Nordrhein-Westfalen",
    "34": "Hessen",                "35": "Hessen",
    "36": "Hessen",                "37": "Niedersachsen",
    "38": "Niedersachsen",         "39": "Sachsen-Anhalt",
    "40": "Nordrhein-Westfalen",   "41": "Nordrhein-Westfalen",
    "42": "Nordrhein-Westfalen",   "44": "Nordrhein-Westfalen",
    "45": "Nordrhein-Westfalen",   "46": "Nordrhein-Westfalen",
    "47": "Nordrhein-Westfalen",   "48": "Nordrhein-Westfalen",
    "49": "Niedersachsen",         "50": "Nordrhein-Westfalen",
    "51": "Nordrhein-Westfalen",   "52": "Nordrhein-Westfalen",
    "53": "Nordrhein-Westfalen",   "54": "Rheinland-Pfalz",
    "55": "Rheinland-Pfalz",       "56": "Rheinland-Pfalz",
    "57": "Nordrhein-Westfalen",   "58": "Nordrhein-Westfalen",
    "59": "Nordrhein-Westfalen",   "60": "Hessen",
    "61": "Hessen",                "63": "Hessen",
    "64": "Hessen",                "65": "Hessen",
    "66": "Saarland",              "67": "Rheinland-Pfalz",
    "68": "Baden-Württemberg",     "69": "Baden-Württemberg",
    "70": "Baden-Württemberg",     "71": "Baden-Württemberg",
    "72": "Baden-Württemberg",     "73": "Baden-Württemberg",
    "74": "Baden-Württemberg",     "75": "Baden-Württemberg",
    "76": "Baden-Württemberg",     "77": "Baden-Württemberg",
    "78": "Baden-Württemberg",     "79": "Baden-Württemberg",
    "80": "Bayern",                "81": "Bayern",
    "82": "Bayern",                "83": "Bayern",
    "84": "Bayern",                "85": "Bayern",
    "86": "Bayern",                "87": "Bayern",
    "88": "Baden-Württemberg",     "89": "Bayern",
    "90": "Bayern",                "91": "Bayern",
    "92": "Bayern",                "93": "Bayern",
    "94": "Bayern",                "95": "Bayern",
    "96": "Bayern",                "97": "Bayern",
    "98": "Thüringen",             "99": "Thüringen",
}

# Date formats North Data may export for last_financial_report_date (String column).
_REPORT_DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%Y/%m/%d", "%d/%m/%Y")

# Status value translation: DB-stored English values → German display strings.
_STATUS_DE: dict[str, str] = {
    "active":      "aktiv",
    "liquidation": "in Liquidation",
    "deleted":     "gelöscht",
    "insolvent":   "insolvent",
    "insolvenz":   "insolvent",
}

# Query-time translation: frontend English dropdown values → German DB values.
# German North Data CSVs store status in German; this map bridges the gap.
_STATUS_QUERY_MAP: dict[str, str] = {
    "active":      "aktiv",
    "liquidation": "in Liquidation",
    "deleted":     "gelöscht",
    "insolvent":   "insolvent",
}


def _derive_bundesland(postal_code: str | None) -> str | None:
    """Return the Bundesland for a German PLZ using a 2-digit prefix lookup."""
    if not postal_code:
        return None
    return _POSTAL_PREFIX_TO_BUNDESLAND.get(str(postal_code).strip()[:2])


def _parse_report_date(s: str) -> datetime | None:
    """Try multiple date formats; fall back to Dec-31 of a bare year string."""
    s = s.strip()
    for fmt in _REPORT_DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    # Year-only value (e.g. "2021") → assume Dec 31 — conservative worst case.
    try:
        year = int(s[:4])
        if 1900 <= year <= 2100:
            return datetime(year, 12, 31)
    except (ValueError, IndexError):
        pass
    return None


def _report_age_days(date_str: str | None) -> int | None:
    """Return days elapsed since the last financial report, or None if unparseable."""
    if not date_str:
        return None
    dt = _parse_report_date(date_str)
    if dt is None:
        return None
    return (datetime.now() - dt).days


def _build_registry_url(
    register_type: str | None,
    register_id: str | None,
    register_court: str | None,
) -> str | None:
    """
    Construct the handelsregister.de deep-link for a German company.

    register_type column holds 'HRB', 'HRA', 'VR', 'GnR', etc.
    register_id   column holds the bare number, but may include the type prefix
                  (e.g. 'HRB 12345') when register_type is absent.
    """
    if not register_id:
        return None

    # Resolve register art — prefer dedicated column, else parse from register_id.
    _TYPE_PATTERN = re.compile(r'^(HRB|HRA|VR|GNR|PR)\s*', re.IGNORECASE)
    art = (register_type or "").strip().upper()
    if not art:
        m = _TYPE_PATTERN.match(register_id.strip())
        art = m.group(1).upper() if m else ""

    # Strip any embedded type prefix to isolate the pure registration number.
    nummer = _TYPE_PATTERN.sub("", register_id.strip()).strip()
    if not nummer:
        return None

    params: dict[str, str] = {}
    if art:
        params["registerArt"] = art
    params["registerNummer"] = nummer
    if register_court:
        params["registerGericht"] = register_court.strip()

    return "https://www.handelsregister.de/rp_web/search.xhtml?" + urllib.parse.urlencode(params)


# ── Scalar helpers ────────────────────────────────────────────────────────────

def _f(val: object) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _fmt(val: float | None) -> str:
    if val is None:
        return "Nicht ausgewiesen"
    sign = "-" if val < 0 else ""
    s = f"{abs(val):,.2f}"
    whole, _, dec = s.partition(".")
    return f"€ {sign}{whole.replace(',', '.')},{dec}"


def _parse_names(text: str | None) -> list[str]:
    """Parse comma-separated or JSON-array names (management / shareholders)."""
    if not text:
        return []
    text = text.strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [str(n).strip() for n in parsed if n]
    except (json.JSONDecodeError, TypeError):
        pass
    return [n.strip() for n in text.split(",") if n.strip()]


def _infer_category(score: int) -> str:
    if score >= 70:
        return "Akute Krise"
    if score >= 50:
        return "Gefährdet"
    if score >= 30:
        return "Angespannt"
    return "Stabil"


def _build_nd_distress_context(result: dict) -> str:
    """
    Build a German-language distress context block appended to the outreach prompt
    so the LLM can explicitly reference §19 InsO, D/E ratio, CAGR, and asset
    recovery values when personalising the cold-outreach email.
    Returns an empty string when no distress metrics are available.
    """
    lines: list[str] = ["\n\nM&A-Distress-Kennzahlen (North Data — für Akquisitionsthese):"]

    equity = result.get("equity_eur")
    if equity is not None:
        flag = " ⚠ §19 InsO: Insolvenzantragspflicht" if equity < 0 else ""
        lines.append(f"  Eigenkapital: {_fmt(equity)}{flag}")

    liab = result.get("liabilities_eur")
    if liab is not None:
        lines.append(f"  Verbindlichkeiten: {_fmt(liab)}")
        if equity is not None and equity != 0:
            lines.append(f"  Verschuldungsgrad (D/E): {liab / equity:.1f}×")

    ecagr = result.get("earnings_cagr_pct")
    if ecagr is not None:
        lines.append(f"  Gewinn-CAGR: {ecagr:+.1f}%")

    rcagr = result.get("revenue_cagr_pct")
    if rcagr is not None:
        lines.append(f"  Umsatz-CAGR: {rcagr:+.1f}%")

    cash = result.get("cash_on_hand_eur")
    if cash is not None:
        lines.append(f"  Kassenbestand: {_fmt(cash)}")

    re_val = result.get("real_estate_eur")
    if re_val is not None:
        lines.append(f"  Immobilienvermögen: {_fmt(re_val)}")

    if len(lines) == 1:
        return ""

    lines.append(
        "\nVerwende diese Kennzahlen, um die Akquisitionsthese im E-Mail zu begründen "
        "(z. B. §19-InsO-Pflicht, Asset-Recovery-Potenzial, CAGR-Rückgang). "
        "Bleibe dabei professionell und vertraulich."
    )
    return "\n".join(lines)


# ── Three-pillar M&A distress scoring ────────────────────────────────────────

def _compute_nd_crisis_score(row: NorthDataCompany) -> tuple[int, str]:
    """
    Three-pillar M&A distress score (0–100). Higher = more distressed AND
    better acquisition target (positive liquidation value).

    Pillar 1 — Cash Bleeding     (0–35 pts): earnings/revenue CAGR + cash burn
    Pillar 2 — Insolvency Risk   (0–45 pts): D/E ratio + §19 InsO (negative equity)
    Pillar 3 — Asset Recovery    (0–20 pts): net liquidation value + real estate quality
    """
    p1 = p2 = p3 = 0

    ecagr  = _f(row.earnings_cagr_pct)
    rcagr  = _f(row.revenue_cagr_pct)
    cash   = _f(row.cash_on_hand_eur)
    ni     = _f(row.earnings_eur_y0)
    rev    = _f(row.revenue_eur_y0)
    equity = _f(row.equity_eur)
    liab   = _f(row.liabilities_eur)
    assets = _f(row.total_assets_eur_y0)
    pension = _f(row.pension_provisions_eur)
    re_val  = _f(row.real_estate_eur)

    # ── Pillar 1: Cash Bleeding ───────────────────────────────────────────────
    if ecagr is not None:
        if ecagr <= -20:
            p1 += 25
        elif ecagr <= -10:
            p1 += 18
        elif ecagr <= -5:
            p1 += 12
        elif ecagr < 0:
            p1 += 6
    elif ni is not None and ni < 0:
        p1 += 8  # fallback: current-year net loss when CAGR unavailable

    if rcagr is not None:
        if rcagr <= -10:
            p1 += 10
        elif rcagr <= -5:
            p1 += 6
        elif rcagr < 0:
            p1 += 3

    # Low cash is a leading insolvency indicator
    if cash is not None:
        if rev is not None and rev > 0 and cash / rev < 0.02:
            p1 += 7   # cash < 2% of revenue — critical
        elif rev is not None and rev > 0 and cash / rev < 0.05:
            p1 += 4
        elif cash < 50_000:
            p1 += 7   # absolute low cash when no revenue baseline

    p1 = min(35, p1)

    # ── Pillar 2: Insolvency Risk ─────────────────────────────────────────────
    if equity is not None and equity < 0:
        # §19 InsO: negative equity = legal obligation to file for insolvency
        p2 = 45
    elif equity is not None and equity == 0:
        p2 = 30
    elif equity is not None and equity > 0 and liab is not None:
        de = liab / equity
        if de >= 10:
            p2 = 40
        elif de >= 5:
            p2 = 30
        elif de >= 3:
            p2 = 20
        elif de >= 1.5:
            p2 = 10
        else:
            p2 = 5
    elif liab is not None and assets is not None and assets > 0:
        # No equity column — use liabilities/assets as proxy
        leverage = liab / assets
        if leverage >= 0.9:
            p2 = 35
        elif leverage >= 0.7:
            p2 = 20
        elif leverage >= 0.5:
            p2 = 10

    p2 = min(45, p2)

    # ── Pillar 3: Asset Recovery Potential ───────────────────────────────────
    if assets is not None and liab is not None:
        net = assets - liab
        if pension is not None:
            net -= pension  # hidden liability reduces recovery

        if net > 0:
            p3 = 10  # positive liquidation value — acquisition has floor value
            if re_val is not None and assets > 0 and re_val / assets >= 0.2:
                p3 += 10  # substantial real estate (≥20% of assets) — high-quality collateral
            elif re_val is not None and re_val > 0:
                p3 += 5

    p3 = min(20, p3)

    score = min(100, max(0, p1 + p2 + p3))
    return score, _infer_category(score)


# ── Normalization helpers ─────────────────────────────────────────────────────

def _signals(row: NorthDataCompany) -> list[str]:
    critical: list[str] = []

    # §19 InsO: negative equity — highest-priority signal, always slot 0
    equity = _f(row.equity_eur)
    if equity is not None and equity < 0:
        critical.append(
            f"⚠ §19 InsO: Negatives Eigenkapital ({_fmt(equity)}) — gesetzliche Insolvenzantragspflicht"
        )

    # Missing annual report anomaly
    age_days = _report_age_days(row.last_financial_report_date)
    if age_days is not None and age_days > 540:
        years = age_days // 365
        critical.append(
            f"⚠ Anomalie: Fehlender oder erheblich verspäteter Jahresabschluss "
            f"(>{years} J., {age_days} Tage seit letzter Einreichung — zuletzt: {row.last_financial_report_date})"
        )

    out: list[str] = []
    ecagr  = _f(row.earnings_cagr_pct)
    rcagr  = _f(row.revenue_cagr_pct)
    liab   = _f(row.liabilities_eur)
    cash   = _f(row.cash_on_hand_eur)
    ni     = _f(row.earnings_eur_y0)
    rev    = _f(row.revenue_eur_y0)

    if ecagr is not None and ecagr < 0:
        out.append(f"Gewinn-CAGR: {ecagr:+.1f}% — mehrjähriger Ergebnisrückgang")
    elif ni is not None and ni < 0:
        out.append(f"Jahresverlust von {_fmt(ni)} im letzten Berichtsjahr")

    if rcagr is not None and rcagr < 0:
        out.append(f"Umsatz-CAGR: {rcagr:+.1f}% — anhaltende Umsatzkontraktion")

    if equity is not None and equity > 0 and liab is not None:
        de = liab / equity
        if de >= 5:
            out.append(f"Hoher Verschuldungsgrad: {de:.1f}× — erhebliches Fremdkapitalrisiko")

    if cash is not None and rev is not None and rev > 0 and cash / rev < 0.02:
        out.append(f"Kritische Liquidität: {_fmt(cash)} (<2% des Umsatzes)")
    elif cash is not None and cash < 50_000:
        out.append(f"Sehr geringer Kassenbestand: {_fmt(cash)}")

    if rev is not None and rev < 0:
        out.append(f"Negativer Umsatz ausgewiesen: {_fmt(rev)}")
    if row.status and row.status.lower() in ("liquidation", "deleted", "insolvent", "insolvenz"):
        out.append(f"Kritischer Registerstatus: {_STATUS_DE.get(row.status.lower(), row.status)}")

    combined = critical + out[: max(0, 5 - len(critical))]
    return combined if combined else ["Finanzdaten vorhanden — siehe Kennzahlenübersicht für Details"]


def _diagnoses(row: NorthDataCompany) -> dict[str, str]:
    ni      = _f(row.earnings_eur_y0)
    assets  = _f(row.total_assets_eur_y0)
    cap     = _f(row.base_capital_eur)
    rev     = _f(row.revenue_eur_y0)
    emp     = row.employee_number_y0
    equity  = _f(row.equity_eur)
    liab    = _f(row.liabilities_eur)
    pension = _f(row.pension_provisions_eur)
    re_val  = _f(row.real_estate_eur)
    ecagr   = _f(row.earnings_cagr_pct)
    rcagr   = _f(row.revenue_cagr_pct)
    cash    = _f(row.cash_on_hand_eur)

    # Solvenz: Eigenkapital + Verschuldungsgrad + §19 InsO
    if equity is not None:
        if equity < 0:
            solvency = f"§19-InsO-Bereich: Eigenkapital {_fmt(equity)}."
        else:
            solvency = f"Eigenkapital: {_fmt(equity)}."
        if liab is not None:
            if equity < 0:
                solvency += f" Verschuldungsgrad undefiniert (negatives Eigenkapital). Verbindlichkeiten: {_fmt(liab)}."
            elif equity != 0:
                solvency += f" Verschuldungsgrad: {liab / equity:.1f}×. Verbindlichkeiten: {_fmt(liab)}."
            else:
                solvency += f" Verbindlichkeiten: {_fmt(liab)}."
    else:
        solvency = f"Stammkapital: {_fmt(cap) if cap is not None else 'nicht ausgewiesen'}."
        if assets is not None and cap and cap != 0:
            solvency += f" Bilanzsumme / Kapital: {assets / cap:.1f}×."

    # Liquidität: Kassenbestand + Umsatz
    if cash is not None:
        liquidity = f"Kassenbestand: {_fmt(cash)}."
        if rev is not None and rev > 0:
            liquidity += f" Kasse/Umsatz: {cash / rev * 100:.1f}%."
    else:
        liquidity = f"Umsatz: {_fmt(rev) if rev is not None else 'nicht ausgewiesen'}."
        if assets and rev and assets != 0:
            liquidity += f" Kapitalumschlag: {rev / assets:.2f}×."

    # Refinanzierung: mehrjähriger CAGR-Trend
    if ecagr is not None or rcagr is not None:
        parts = [f"Jahresergebnis ({row.financial_year_y0 or 'aktuell'}): {_fmt(ni) if ni is not None else 'nicht ausgewiesen'}."]
        if ecagr is not None:
            parts.append(f"Gewinn-CAGR: {ecagr:+.1f}%.")
        if rcagr is not None:
            parts.append(f"Umsatz-CAGR: {rcagr:+.1f}%.")
        refinancing = " ".join(parts)
    else:
        refinancing = (
            f"Jahresergebnis ({row.financial_year_y0 or 'aktuell'}): {_fmt(ni) if ni is not None else 'nicht ausgewiesen'}."
            " CAGR-Daten in diesem Export nicht verfügbar."
        )

    wc = f"Mitarbeiter: {emp:,}" if emp is not None else "Mitarbeiter: nicht ausgewiesen"

    # Bilanzqualität: Nettoliquidationswert mit Pensionsabzug
    bs = f"Jahresabschluss: {row.financial_year_y0 or 'k. A.'}."
    if assets is not None:
        bs += f" Bilanzsumme: {_fmt(assets)}."
    if assets is not None and liab is not None:
        net = assets - liab - (pension or 0)
        label = "Nettoliquidationswert (nach Pensionsrückstellungen)" if pension else "Nettovermögen"
        bs += f" {label}: {_fmt(net)}."
    if re_val is not None:
        bs += f" Immobilien: {_fmt(re_val)}."
    bs += f" Rechtsform: {row.legal_form or 'nicht ausgewiesen'}."

    return {
        "solvency":        solvency,
        "liquidity":       liquidity,
        "refinancing":     refinancing,
        "working_capital": wc,
        "balance_sheet":   bs,
    }


def _ratio_overview(row: NorthDataCompany) -> str:
    yr = row.financial_year_y0
    if not yr:
        return "Berichtszeitraum nicht ausgewiesen"

    ecagr  = _f(row.earnings_cagr_pct)
    rcagr  = _f(row.revenue_cagr_pct)
    equity = _f(row.equity_eur)
    liab   = _f(row.liabilities_eur)

    parts = [
        f"{yr}",
        f"Bilanzsumme: {_fmt(_f(row.total_assets_eur_y0))}",
        f"Umsatz: {_fmt(_f(row.revenue_eur_y0))}",
        f"Jahresergebnis: {_fmt(_f(row.earnings_eur_y0))}",
    ]
    if ecagr is not None:
        parts.append(f"Gewinn-CAGR: {ecagr:+.1f}%")
    if rcagr is not None:
        parts.append(f"Umsatz-CAGR: {rcagr:+.1f}%")
    if equity is not None:
        parts.append(f"Eigenkapital: {_fmt(equity)}")
    if equity is not None and liab is not None and equity != 0:
        parts.append(f"D/E: {liab / equity:.1f}×")

    return "  |  ".join(parts)


# ── json_strict payload builder ───────────────────────────────────────────────

def _executive_json_strict(
    row: NorthDataCompany,
    score: int,
    category: str,
    bundesland: str | None,
) -> str:
    """
    Build the Energy-Play executive summary: a pretty-printed JSON string
    containing raw German text fields, resolution/founding dates, and all
    financial data as unformatted numbers for downstream processing.
    """
    equity = _f(row.equity_eur)
    liab   = _f(row.liabilities_eur)
    de_ratio: float | None = None
    if equity is not None and liab is not None and equity != 0:
        de_ratio = round(liab / equity, 2)

    payload: dict = {
        # ── Corporate identity (German text preserved verbatim) ───────────
        "unternehmensgegenstand": row.subject,
        "rechtsform":             row.legal_form,
        "status":                 row.status,
        # ── Founding ─────────────────────────────────────────────────────
        "gruendungsjahr":         row.founded_year,
        # ── Registry ─────────────────────────────────────────────────────
        "handelsregisternummer":  row.register_id,
        "registergericht":        row.register_court,
        # ── Location ─────────────────────────────────────────────────────
        "ort":                    row.city,
        "bundesland":             bundesland,
        "postleitzahl":           row.postal_code,
        # ── Sector ───────────────────────────────────────────────────────
        "branchencode":           row.industry_code,
        "branchensegment":        row.industry_segment,
        # ── Financials snapshot (raw numbers) ─────────────────────────────
        "finanzjahr":             row.financial_year_y0,
        "umsatz_eur":             _f(row.revenue_eur_y0),
        "ergebnis_eur":           _f(row.earnings_eur_y0),
        "bilanzsumme_eur":        _f(row.total_assets_eur_y0),
        "stammkapital_eur":       _f(row.base_capital_eur),
        "mitarbeiter":            row.employee_number_y0,
        # ── M&A Distress Core — P0/P1 metrics ────────────────────────────
        "eigenkapital_eur":           equity,
        "verbindlichkeiten_eur":      liab,
        "fremdkapitalquotient":       de_ratio,       # D/E ratio; negative = §19 InsO territory
        "kassenbestand_eur":          _f(row.cash_on_hand_eur),
        "pensionsrueckstellungen_eur":_f(row.pension_provisions_eur),
        "immobilien_eur":             _f(row.real_estate_eur),
        "gewinn_cagr_pct":            _f(row.earnings_cagr_pct),
        "umsatz_cagr_pct":            _f(row.revenue_cagr_pct),
        # ── Risk ─────────────────────────────────────────────────────────
        "krisenscore":            score,
        "risikoklasse":           category,
        # ── Report metadata ───────────────────────────────────────────────
        "letzter_jahresabschluss": row.last_financial_report_date,
    }
    # Strip keys whose value is None to keep the payload lean.
    return json.dumps(
        {k: v for k, v in payload.items() if v is not None},
        ensure_ascii=False,
        indent=2,
    )


# ── Row → CompanyResult dict ──────────────────────────────────────────────────

def _normalize(row: NorthDataCompany, rank: int, fmt: str = "narrative") -> dict:
    """
    Map a NorthDataCompany ORM row to the CompanyResult SSE payload shape.
    Every field that CompanyCard renders must be populated (even if empty string).
    """
    ni = _f(row.earnings_eur_y0)

    # Live-compute the crisis score from the distress columns if any are present.
    # Fall back to a DB-stored pre-computed score only when all distress columns are NULL.
    _has_distress_data = any(
        _f(v) is not None
        for v in [row.equity_eur, row.liabilities_eur, row.earnings_cagr_pct, row.revenue_cagr_pct]
    )
    if _has_distress_data:
        score, category = _compute_nd_crisis_score(row)
    else:
        score_f  = _f(row.crisis_score)
        score    = int(score_f) if score_f is not None else 0
        category = row.crisis_category or _infer_category(score)

    # ── Bundesland — derive from PLZ (state column removed; not in 49-col CSV) ──
    bundesland: str | None = _derive_bundesland(row.postal_code)

    addr_parts = [p for p in [
        row.street,
        " ".join(filter(None, [row.postal_code, row.city])),
        bundesland,
    ] if p]

    # ── Executive summary — branch on output format ───────────────────────────
    if fmt == "json_strict":
        executive_summary = _executive_json_strict(row, score, category, bundesland)
    else:
        summary_parts: list[str] = []
        if row.subject:
            summary_parts.append(row.subject[:250].rstrip(".") + ".")
        if row.industry_segment:
            summary_parts.append(f"Branche: {row.industry_segment}.")
        if row.city:
            location_label = f"{row.city}, {bundesland}" if bundesland else row.city
            summary_parts.append(f"Standort: {location_label}.")
        if score > 0:
            summary_parts.append(f"Krisenindex: {score}/100 ({category}).")
        executive_summary = " ".join(summary_parts) or "Unternehmensprofil aus North-Data-Datenbank."

    gaps = [
        g for cond, g in [
            (ni is None,                       "Jahresergebnis nicht ausgewiesen"),
            (not _f(row.revenue_eur_y0),       "Umsatz nicht ausgewiesen"),
            (not row.management_names,         "Geschäftsführer nicht verfügbar"),
        ] if cond
    ]

    # ── Registry URL — deep-link into handelsregister.de ─────────────────────
    # register_type column removed; _build_registry_url parses type from register_id if needed.
    registry_url = _build_registry_url(None, row.register_id, row.register_court)

    next_steps: list[str] = []
    if registry_url:
        next_steps.append(f"Handelsregister: {registry_url}")
    elif row.register_id and row.register_court:
        # Fallback plain-text reference when URL cannot be constructed.
        next_steps.append(f"Unternehmensregister: {row.register_id} @ {row.register_court}")
    if not row.email and not row.website:
        next_steps.append("Kontakte über LinkedIn / Google recherchieren")
    if row.last_financial_report_date:
        next_steps.append(f"Letzter Jahresabschluss: {row.last_financial_report_date}")

    diag = _diagnoses(row)

    return {
        "rank":    rank,
        "company_id": str(row.northdata_id or row.register_id or row.id),
        "name":    row.name or "",
        "company_name": row.name or "",   # alias for _build_html compatibility
        "score":   score,
        "category": category,
        "provider": "North Data DB",
        "executive_summary": executive_summary,
        "top_warning_signals": _signals(row),
        "diagnosis_solvency":              diag["solvency"],
        "diagnosis_liquidity":             diag["liquidity"],
        "diagnosis_refinancing":           diag["refinancing"],
        "diagnosis_working_capital":       diag["working_capital"],
        "diagnosis_balance_sheet_quality": diag["balance_sheet"],
        "data_gaps":         "; ".join(gaps),
        "next_review_steps": "; ".join(next_steps) or "Aktuelle Finanzdaten bei der Geschäftsführung anfordern",
        "ratio_overview":    _ratio_overview(row),
        "last_year_net_income_eur":       ni,
        "last_year_net_income_formatted": _fmt(ni),
        "is_profit_hidden":   ni is None,
        "address_formatted": ", ".join(addr_parts),
        "management_names":  _parse_names(row.management_names),
        "email":       row.email or None,
        "website":     row.website or None,
        "linkedin_url": None,
        "has_outreach_draft": False,
        "outreach_draft":     "",
        # M&A Distress Core — raw values for frontend highlighting
        "equity_eur":        _f(row.equity_eur),
        "liabilities_eur":   _f(row.liabilities_eur),
        "real_estate_eur":   _f(row.real_estate_eur),
        "earnings_cagr_pct": _f(row.earnings_cagr_pct),
        "revenue_cagr_pct":  _f(row.revenue_cagr_pct),
        "cash_on_hand_eur":  _f(row.cash_on_hand_eur),
    }


# ── Cache-miss admin alert ────────────────────────────────────────────────────

_FILTER_LABELS: dict[str, str] = {
    "nd_min_revenue":        "Min Revenue (EUR)",
    "nd_max_revenue":        "Max Revenue (EUR)",
    "nd_location_city":      "City / Region",
    "nd_industry_segment":   "Industry Segment",
    "nd_keyword_subject":    "Keyword (Subject)",
    "nd_min_total_assets":   "Min Total Assets (EUR)",
    "nd_max_total_assets":   "Max Total Assets (EUR)",
    "nd_min_employees":      "Min Employees",
    "nd_max_employees":      "Max Employees",
    "nd_min_base_capital":   "Min Base Capital (EUR)",
    "nd_max_base_capital":   "Max Base Capital (EUR)",
    "nd_industry_prefix":    "Industry Code Prefix (NACE)",
    "nd_min_revenue_cagr":   "Min Revenue CAGR",
    "nd_min_earnings_cagr":  "Min Earnings CAGR",
    "nd_min_earnings":            "Min Earnings (EUR)",
    "nd_max_earnings":            "Max Earnings (EUR)",
    "nd_max_equity_eur":          "Max Equity (EUR) — §19 InsO filter",
    "nd_min_real_estate_eur":     "Min Real Estate (EUR)",
    "nd_max_earnings_cagr_pct":   "Max Earnings CAGR (%)",
    "nd_min_revenue_cagr_pct":    "Min Revenue CAGR (%)",
}


def _send_cache_miss_alert(filters: dict, admin_email: str) -> None:
    """Fire a Resend email asking the admin to import the matching North Data CSV."""
    api_key   = os.getenv("RESEND_API_KEY", "").strip()
    from_addr = os.getenv("EMAIL_FROM",    "").strip()
    if not api_key:
        logger.warning("RESEND_API_KEY not set — cache-miss alert skipped.")
        return

    rows_html = "".join(
        f"<tr>"
        f"<td style='padding:7px 14px;color:#8895a7;font-size:12px;border-bottom:1px solid rgba(255,255,255,0.04);'>"
        f"{_FILTER_LABELS.get(k, k)}</td>"
        f"<td style='padding:7px 14px;color:#fff;font-weight:600;font-size:12px;border-bottom:1px solid rgba(255,255,255,0.04);'>"
        f"{v}</td></tr>"
        for k, v in filters.items()
        if k.startswith("nd_") and v not in (None, "", 0)
    ) or ("<tr><td colspan='2' style='padding:7px 14px;color:#4e5f72;font-size:12px;'>"
          "No specific filters — general query</td></tr>")

    html = f"""<!DOCTYPE html><html lang="en"><body style="background:#070b10;margin:0;padding:32px;font-family:'Segoe UI',sans-serif;">
<div style="max-width:520px;margin:0 auto;background:#0c1219;border:1px solid rgba(0,212,160,0.2);border-radius:12px;padding:32px;">
  <div style="display:inline-block;background:rgba(0,212,160,0.1);border:1px solid rgba(0,212,160,0.3);color:#00d4aa;border-radius:20px;padding:4px 14px;font-size:11px;font-weight:700;letter-spacing:0.06em;margin-bottom:20px;">◈ DEAL CATCHER · DATA REQUEST</div>
  <h2 style="color:#fff;font-size:1.1rem;font-weight:800;margin:0 0 10px;">North Data Import Required</h2>
  <p style="color:#8895a7;font-size:13px;line-height:1.6;margin:0 0 20px;">
    A search returned <strong style="color:#ef4444;">0 results</strong> from the local North Data
    database for the filters below. Please export and upload the matching CSV from
    <a href="https://www.northdata.de" style="color:#00d4aa;text-decoration:none;">northdata.de</a>
    via the Admin → North Data Ingestion panel.
  </p>
  <table style="width:100%;border-collapse:collapse;background:#070b10;border-radius:8px;overflow:hidden;">
    <thead><tr style="background:rgba(0,212,160,0.08);">
      <th style="padding:8px 14px;text-align:left;color:#00d4aa;font-size:10px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;">Filter</th>
      <th style="padding:8px 14px;text-align:left;color:#00d4aa;font-size:10px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;">Value</th>
    </tr></thead>
    <tbody>{rows_html}</tbody>
  </table>
  <p style="margin-top:24px;color:#4e5f72;font-size:11px;border-top:1px solid rgba(255,255,255,0.06);padding-top:16px;">
    Automated alert · Deal Catcher AI Agent · {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}
  </p>
</div></body></html>"""

    resend.api_key = api_key
    try:
        resend.Emails.send({
            "from":    from_addr or "Deal Catcher <onboarding@resend.dev>",
            "to":      [admin_email],
            "subject": "◈ Deal Catcher — North Data Import Request",
            "html":    html,
        })
        logger.info("Cache-miss alert sent to %s", admin_email)
    except Exception as exc:
        logger.warning("Cache-miss alert failed: %s", exc)


# ── Entry point ───────────────────────────────────────────────────────────────

def run_north_data_search(scan_id: str, filters: dict, admin_email: str) -> None:
    """
    Execute a North Data DB search and stream results via SSE.
    Dispatched as a FastAPI BackgroundTask — runs in a thread-pool worker.
    """
    def emit(event_type: str, data: dict) -> None:
        event_bus.emit(scan_id, event_type, data)

    db = SessionLocal()
    try:
        emit("step", {"message": "North-Data-Datenbank wird abgefragt…"})

        # ── Dynamic filter construction ───────────────────────────────────
        q = select(NorthDataCompany).where(NorthDataCompany.name.isnot(None))

        if filters.get("nd_min_revenue") is not None:
            q = q.where(NorthDataCompany.revenue_eur_y0 >= float(filters["nd_min_revenue"]))
        if filters.get("nd_max_revenue") is not None:
            q = q.where(NorthDataCompany.revenue_eur_y0 <= float(filters["nd_max_revenue"]))
        if filters.get("nd_location_city"):
            q = q.where(NorthDataCompany.city.ilike(f"%{filters['nd_location_city']}%"))
        if filters.get("nd_industry_segment"):
            _ind_token = filters["nd_industry_segment"]
            q = q.where(
                or_(
                    NorthDataCompany.industry_segment.ilike(f"%{_ind_token}%"),
                    func.to_tsvector('german', func.coalesce(NorthDataCompany.subject, '')).op('@@')(
                        func.plainto_tsquery('german', _ind_token)
                    ),
                )
            )
        if filters.get("nd_keyword_subject"):
            tokens = [t.strip() for t in filters["nd_keyword_subject"].split(",") if t.strip()]
            if tokens:
                q = q.where(or_(*(
                    cond
                    for token in tokens
                    for cond in (
                        # Literal substring on name — company names are searched exactly.
                        NorthDataCompany.name.ilike(f"%{token}%"),
                        # Literal substring on WZ industry segment — catches "H49…Transport…".
                        NorthDataCompany.industry_segment.ilike(f"%{token}%"),
                        # German FTS on subject (Gegenstand) — stems "transport" to match
                        # "Güterbeförderung", "Spedition", "Verkehr" via 'german' dictionary.
                        func.to_tsvector('german', func.coalesce(NorthDataCompany.subject, '')).op('@@')(
                            func.plainto_tsquery('german', token)
                        ),
                    )
                )))
        if filters.get("nd_company_status"):
            raw_status = filters["nd_company_status"]
            db_status = _STATUS_QUERY_MAP.get(raw_status.lower(), raw_status)
            q = q.where(NorthDataCompany.status.ilike(f"%{db_status}%"))
        if filters.get("nd_legal_form"):
            q = q.where(NorthDataCompany.legal_form.ilike(f"%{filters['nd_legal_form']}%"))
        if filters.get("nd_founded_before") is not None:
            q = q.where(NorthDataCompany.founded_year <= int(filters["nd_founded_before"]))
        if filters.get("nd_distress_only"):
            q = q.where(NorthDataCompany.earnings_eur_y0 <= 0)
        if filters.get("nd_min_total_assets") is not None:
            q = q.where(NorthDataCompany.total_assets_eur_y0 >= float(filters["nd_min_total_assets"]))
        if filters.get("nd_max_total_assets") is not None:
            q = q.where(NorthDataCompany.total_assets_eur_y0 <= float(filters["nd_max_total_assets"]))
        if filters.get("nd_min_employees") is not None:
            q = q.where(NorthDataCompany.employee_number_y0 >= int(filters["nd_min_employees"]))
        if filters.get("nd_max_employees") is not None:
            q = q.where(NorthDataCompany.employee_number_y0 <= int(filters["nd_max_employees"]))
        if filters.get("nd_min_base_capital") is not None:
            q = q.where(NorthDataCompany.base_capital_eur >= float(filters["nd_min_base_capital"]))
        if filters.get("nd_max_base_capital") is not None:
            q = q.where(NorthDataCompany.base_capital_eur <= float(filters["nd_max_base_capital"]))
        if filters.get("nd_industry_prefix"):
            q = q.where(NorthDataCompany.industry_code.ilike(f"{filters['nd_industry_prefix']}%"))
        if filters.get("nd_min_revenue_cagr") is not None:
            q = q.where(NorthDataCompany.revenue_cagr_pct >= float(filters["nd_min_revenue_cagr"]))
        if filters.get("nd_min_earnings_cagr") is not None:
            q = q.where(NorthDataCompany.earnings_cagr_pct >= float(filters["nd_min_earnings_cagr"]))
        if filters.get("nd_min_earnings") is not None:
            q = q.where(NorthDataCompany.earnings_eur_y0 >= float(filters["nd_min_earnings"]))
        if filters.get("nd_max_earnings") is not None:
            q = q.where(NorthDataCompany.earnings_eur_y0 <= float(filters["nd_max_earnings"]))
        # ── Distress Core — Golden Metrics ────────────────────────────────
        if filters.get("nd_max_equity_eur") is not None:
            q = q.where(NorthDataCompany.equity_eur <= float(filters["nd_max_equity_eur"]))
        if filters.get("nd_min_real_estate_eur") is not None:
            q = q.where(NorthDataCompany.real_estate_eur >= float(filters["nd_min_real_estate_eur"]))
        if filters.get("nd_max_earnings_cagr_pct") is not None:
            q = q.where(NorthDataCompany.earnings_cagr_pct <= float(filters["nd_max_earnings_cagr_pct"]))
        if filters.get("nd_min_revenue_cagr_pct") is not None:
            q = q.where(NorthDataCompany.revenue_cagr_pct >= float(filters["nd_min_revenue_cagr_pct"]))

        # ── Pagination ────────────────────────────────────────────────────
        page   = max(1, int(filters.get("page") or 1))
        offset = (page - 1) * PAGE_SIZE

        # COUNT uses the same WHERE clauses before ORDER BY / LIMIT are applied.
        total_matches = db.execute(
            select(func.count()).select_from(q.subquery())
        ).scalar_one()

        # Sort priority: negative equity (§19 InsO) first → pre-computed score desc →
        # most negative earnings (worst cash bleeder) → most negative CAGR
        q = q.order_by(
            NorthDataCompany.equity_eur.asc().nullslast(),          # negative equity rises to top
            NorthDataCompany.crisis_score.desc().nullslast(),
            NorthDataCompany.earnings_eur_y0.asc().nullslast(),
            NorthDataCompany.earnings_cagr_pct.asc().nullslast(),
        ).offset(offset).limit(PAGE_SIZE)

        rows = db.execute(q).scalars().all()
        emit("step", {"message": f"Abfrage abgeschlossen — {len(rows)} von {total_matches} Treffern (Seite {page})."})

        # ── Cache miss ────────────────────────────────────────────────────
        if not rows:
            emit("step", {
                "message": (
                    "⚠ Keine Unternehmen im lokalen Datensatz für diese Filter gefunden. "
                    "Ein automatischer Import-Antrag wurde an den Administrator gesendet."
                )
            })
            _send_cache_miss_alert(filters, admin_email)
            emit("step", {
                "message": "Administrator benachrichtigt — North-Data-CSV-Import innerhalb von 24 Stunden erwartet."
            })
            emit("done", {"total": 0})
            return

        # ── Outreach configuration ────────────────────────────────────────
        nd_generate_outreach      = bool(filters.get("nd_generate_outreach"))
        nd_language               = str(filters.get("nd_outreach_language") or "de")
        nd_min_score_for_outreach = int(filters.get("nd_min_crisis_score_for_outreach") or 0)
        nd_max_drafts             = int(filters.get("nd_max_outreach_drafts") or 10)

        # Initialise the LLM chain once per scan (lazy; skipped when outreach disabled).
        outreach_chain: ReportGenerator | None = None
        if nd_generate_outreach:
            emit("step", {"message": "Outreach-LLM-Kette wird initialisiert…"})
            outreach_chain = ReportGenerator()

        outreach_count = 0
        all_results: list[dict] = []

        # ── Stream results ────────────────────────────────────────────────
        output_fmt = filters.get("nd_output_format") or "narrative"
        for rank, row in enumerate(rows, 1):
            try:
                result = _normalize(row, rank, output_fmt)

                # ── Outreach draft (conditional) ──────────────────────────
                if (
                    outreach_chain is not None
                    and outreach_count < nd_max_drafts
                    and result["score"] >= nd_min_score_for_outreach
                ):
                    try:
                        distress_ctx = _build_nd_distress_context(result)
                        draft = outreach_chain.generate_outreach_draft(
                            company_name=result["name"],
                            management_names=result["management_names"],
                            is_profit_hidden=result["is_profit_hidden"],
                            language=nd_language,
                            industry=row.industry_segment or "",
                            address_formatted=result["address_formatted"],
                            score=result["score"],
                            net_income_display=result["last_year_net_income_formatted"],
                            distress_context=distress_ctx,
                        )
                        if draft:
                            result["has_outreach_draft"] = True
                            result["outreach_draft"] = draft
                            outreach_count += 1
                            logger.info(
                                "Outreach draft #%d generated for %s (score=%d)",
                                outreach_count, row.name, result["score"],
                            )
                    except Exception as exc:
                        logger.warning(
                            "Outreach draft failed for row id=%s (%s): %s",
                            row.id, row.name, exc,
                        )
                        emit("step", {
                            "message": f"⚠ Outreach-Entwurf fehlgeschlagen für {row.name}: {exc}"
                        })

                all_results.append(result)
                emit("company_analyzed", result)
            except Exception as exc:
                logger.warning("Normalization failed for row id=%s: %s", row.id, exc)

        # ── Email dispatch ────────────────────────────────────────────────
        nd_send_email: bool = bool(
            filters.get("send_email") if "send_email" in filters
            else os.getenv("SEND_EMAIL", "false").lower() == "true"
        )
        nd_email_to: str = (filters.get("email_to") or os.getenv("EMAIL_TO", "")).strip()
        nd_report_language: str = (
            filters.get("report_language")
            or (os.getenv("REPORT_LANGUAGE") or "de").strip().lower()
            or "de"
        )

        if nd_send_email and nd_email_to and all_results:
            nd_email_min_score: int = int(
                filters["email_min_crisis_score"]
                if "email_min_crisis_score" in filters and filters["email_min_crisis_score"] is not None
                else int(os.getenv("EMAIL_MIN_CRISIS_SCORE", "30"))
            )
            from types import SimpleNamespace
            filtered_for_email = [
                SimpleNamespace(**r)
                for r in all_results
                if r["score"] >= nd_email_min_score
            ]
            if filtered_for_email:
                try:
                    from src.email_service import send_executive_report
                    send_executive_report(filtered_for_email, nd_email_to, language=nd_report_language)
                    emit("email_sent", {"recipient": nd_email_to, "count": len(filtered_for_email)})
                except Exception as exc:
                    logger.warning("Email failed for North Data scan %s: %s", scan_id, exc)
                    emit("step", {"message": f"E-Mail-Versand fehlgeschlagen: {exc}"})
            else:
                emit("step", {
                    "message": f"E-Mail nicht gesendet: keine Unternehmen erfüllen die Kriterien (Krisenindex ≥ {nd_email_min_score})."
                })

        emit("done", {"total": len(rows), "total_matches": total_matches, "page": page})

    except Exception as exc:
        logger.exception("North Data search %s failed", scan_id)
        emit("error", {"message": str(exc)})

    finally:
        db.close()
        event_bus.close(scan_id)

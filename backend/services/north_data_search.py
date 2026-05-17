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
from sqlalchemy import or_, select

from backend.database import SessionLocal
from backend.models.north_data import NorthDataCompany
from backend.services.event_bus import event_bus

logger = logging.getLogger(__name__)

_MAX_RESULTS = 100   # cap per query — prevents accidental full-table dumps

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
        return "Acute Crisis"
    if score >= 50:
        return "At Risk"
    if score >= 30:
        return "Strained"
    return "Stable"


# ── Normalization helpers ─────────────────────────────────────────────────────

def _signals(row: NorthDataCompany) -> list[str]:
    # ── Missing Annual Report anomaly — always slot 0 when triggered ──────────
    critical: list[str] = []
    age_days = _report_age_days(row.last_financial_report_date)
    if age_days is not None and age_days > 540:
        years = age_days // 365
        critical.append(
            f"⚠ Anomaly: Missing or severely delayed annual report "
            f"(>{years} yr, {age_days} days since last filing — last: {row.last_financial_report_date})"
        )

    # ── Standard financial distress signals (capped so total list stays ≤ 5) ──
    out: list[str] = []
    ni, ni1 = _f(row.earnings_eur_y0), _f(row.earnings_eur_y1)
    rv, rv1 = _f(row.revenue_eur_y0),  _f(row.revenue_eur_y1)
    assets  = _f(row.total_assets_eur_y0)
    cap     = _f(row.base_capital_eur)

    if ni is not None and ni < 0:
        out.append(f"Net loss of {_fmt(ni)} in most recent reporting year")
    if ni is not None and ni1 is not None and ni < ni1:
        out.append(f"Earnings declined {_fmt(ni1)} → {_fmt(ni)}")
    if rv is not None and rv1 is not None and rv1 != 0 and rv < rv1 * 0.9:
        out.append(f"Revenue contracted {abs((rv1 - rv) / rv1 * 100):.1f}% YoY")
    if assets is not None and cap is not None and cap > 0 and assets < cap * 1.5:
        out.append("Total assets close to base capital — possible equity erosion")
    if row.status and row.status.lower() in ("liquidation", "deleted", "insolvent", "insolvenz"):
        out.append(f"Adverse registry status: {row.status}")

    # Critical signals occupy the front; financial signals fill remaining slots up to 5.
    combined = critical + out[: max(0, 5 - len(critical))]
    return combined if combined else ["Financial data available — see ratio overview for full metrics"]


def _diagnoses(row: NorthDataCompany) -> dict[str, str]:
    ni, ni1, ni2 = _f(row.earnings_eur_y0), _f(row.earnings_eur_y1), _f(row.earnings_eur_y2)
    assets = _f(row.total_assets_eur_y0)
    cap    = _f(row.base_capital_eur)
    rev    = _f(row.revenue_eur_y0)
    emp    = row.employee_number_y0
    emp1   = row.employee_number_y1

    solvency = f"Base capital: {_fmt(cap) if cap is not None else 'not disclosed'}."
    if assets is not None and cap and cap != 0:
        solvency += f" Assets / capital: {assets / cap:.1f}×."

    liquidity = f"Revenue (Y0): {_fmt(rev) if rev is not None else 'not disclosed'}."
    if assets and rev and assets != 0:
        liquidity += f" Asset turnover: {rev / assets:.2f}×."

    trend = " · ".join(
        f"{y}: {_fmt(v)}"
        for y, v in [(row.financial_year_y0, ni), (row.financial_year_y1, ni1), (row.financial_year_y2, ni2)]
        if y and v is not None
    )
    refinancing = f"Earnings trend: {trend or 'insufficient data'}"

    wc = f"Employees: {emp:,}" if emp is not None else "Employees: not disclosed"
    if emp is not None and emp1 is not None and emp1 > 0:
        delta = (emp - emp1) / emp1 * 100
        direction = "stable" if abs(delta) < 5 else ("expanding" if delta > 0 else "contracting")
        wc += f" ({direction}, {delta:+.1f}% YoY)"

    bs = f"Balance sheet year: {row.financial_year_y0 or 'N/A'}."
    if assets is not None:
        bs += f" Total assets: {_fmt(assets)}."
    bs += f" Legal form: {row.legal_form or 'not disclosed'}."

    return {
        "solvency":        solvency,
        "liquidity":       liquidity,
        "refinancing":     refinancing,
        "working_capital": wc,
        "balance_sheet":   bs,
    }


def _ratio_overview(row: NorthDataCompany) -> str:
    lines: list[str] = []
    for yr, assets, rev, earn in [
        (row.financial_year_y0, row.total_assets_eur_y0, row.revenue_eur_y0, row.earnings_eur_y0),
        (row.financial_year_y1, row.total_assets_eur_y1, row.revenue_eur_y1, row.earnings_eur_y1),
        (row.financial_year_y2, row.total_assets_eur_y2, row.revenue_eur_y2, row.earnings_eur_y2),
    ]:
        if not yr:
            continue
        lines.append(
            f"{yr}  Assets: {_fmt(_f(assets))}  "
            f"Revenue: {_fmt(_f(rev))}  "
            f"Earnings: {_fmt(_f(earn))}"
        )
    return "\n".join(lines)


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
    payload: dict = {
        # ── Corporate identity (German text preserved verbatim) ───────────
        "unternehmensgegenstand": row.subject,           # exact German business purpose
        "rechtsform":             row.legal_form,
        "status":                 row.status,
        # ── Dates (founding + resolution) ────────────────────────────────
        "gruendungsjahr":         row.founded_year,
        "gruendungsdatum":        row.founded_date,
        "liquidationsdatum":      row.liquidation_date,  # resolution date
        # ── Registry ─────────────────────────────────────────────────────
        "handelsregisternummer":  row.register_id,
        "registerart":            row.register_type,
        "registergericht":        row.register_court,
        # ── Location ─────────────────────────────────────────────────────
        "ort":                    row.city,
        "bundesland":             bundesland,
        "postleitzahl":           row.postal_code,
        # ── Sector ───────────────────────────────────────────────────────
        "branchencode":           row.industry_code,
        "branchensegment":        row.industry_segment,
        # ── Financials Y0 (raw numbers — no EUR formatting) ───────────────
        "finanzjahr":             row.financial_year_y0,
        "umsatz_eur":             _f(row.revenue_eur_y0),
        "ergebnis_eur":           _f(row.earnings_eur_y0),
        "bilanzsumme_eur":        _f(row.total_assets_eur_y0),
        "stammkapital_eur":       _f(row.base_capital_eur),
        "mitarbeiter":            row.employee_number_y0,
        # ── Prior year deltas ─────────────────────────────────────────────
        "vorjahr_umsatz_eur":     _f(row.revenue_eur_y1),
        "vorjahr_ergebnis_eur":   _f(row.earnings_eur_y1),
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
    ni      = _f(row.earnings_eur_y0)
    score_f = _f(row.crisis_score)
    score   = int(score_f) if score_f is not None else 0
    category = row.crisis_category or _infer_category(score)

    # ── Bundesland — use CSV-sourced state column; derive from PLZ if absent ──
    bundesland: str | None = row.state or _derive_bundesland(row.postal_code)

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
            summary_parts.append(f"Sector: {row.industry_segment}.")
        if row.city:
            location_label = f"{row.city}, {bundesland}" if bundesland else row.city
            summary_parts.append(f"Location: {location_label}.")
        if score > 0:
            summary_parts.append(f"Crisis score: {score}/100 ({category}).")
        executive_summary = " ".join(summary_parts) or "Company profile from North Data registry."

    gaps = [
        g for cond, g in [
            (ni is None,                       "earnings not disclosed"),
            (not _f(row.revenue_eur_y0),       "revenue not disclosed"),
            (not row.management_names,         "management names unavailable"),
        ] if cond
    ]

    # ── Registry URL — deep-link into handelsregister.de ─────────────────────
    registry_url = _build_registry_url(row.register_type, row.register_id, row.register_court)

    next_steps: list[str] = []
    if registry_url:
        next_steps.append(f"Handelsregister: {registry_url}")
    elif row.register_id and row.register_court:
        # Fallback plain-text reference when URL cannot be constructed.
        next_steps.append(f"Unternehmensregister: {row.register_id} @ {row.register_court}")
    if not row.email and not row.website:
        next_steps.append("Research contacts via LinkedIn / Google")
    if row.last_financial_report_date:
        next_steps.append(f"Latest annual report: {row.last_financial_report_date}")

    diag = _diagnoses(row)

    return {
        "rank":    rank,
        "company_id": str(row.northdata_id or row.register_id or row.id),
        "name":    row.name or "",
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
        "next_review_steps": "; ".join(next_steps) or "Request updated financials from management",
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
    }


# ── Cache-miss admin alert ────────────────────────────────────────────────────

_FILTER_LABELS: dict[str, str] = {
    "nd_min_revenue":      "Min Revenue (EUR)",
    "nd_max_revenue":      "Max Revenue (EUR)",
    "nd_location_city":    "City / Region",
    "nd_industry_segment": "Industry Segment",
    "nd_keyword_subject":  "Keyword (Subject)",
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
        emit("step", {"message": "Querying North Data local database…"})

        # ── Dynamic filter construction ───────────────────────────────────
        q = select(NorthDataCompany).where(NorthDataCompany.name.isnot(None))

        if filters.get("nd_min_revenue") is not None:
            q = q.where(NorthDataCompany.revenue_eur_y0 >= float(filters["nd_min_revenue"]))
        if filters.get("nd_max_revenue") is not None:
            q = q.where(NorthDataCompany.revenue_eur_y0 <= float(filters["nd_max_revenue"]))
        if filters.get("nd_location_city"):
            q = q.where(NorthDataCompany.city.ilike(f"%{filters['nd_location_city']}%"))
        if filters.get("nd_industry_segment"):
            q = q.where(NorthDataCompany.industry_segment.ilike(f"%{filters['nd_industry_segment']}%"))
        if filters.get("nd_keyword_subject"):
            kw = filters["nd_keyword_subject"]
            q = q.where(or_(
                NorthDataCompany.subject.ilike(f"%{kw}%"),
                NorthDataCompany.name.ilike(f"%{kw}%"),
            ))
        if filters.get("nd_company_status"):
            q = q.where(NorthDataCompany.status.ilike(f"%{filters['nd_company_status']}%"))
        if filters.get("nd_legal_form"):
            q = q.where(NorthDataCompany.legal_form.ilike(f"%{filters['nd_legal_form']}%"))
        if filters.get("nd_founded_before") is not None:
            q = q.where(NorthDataCompany.founded_year <= int(filters["nd_founded_before"]))
        if filters.get("nd_distress_only"):
            q = q.where(NorthDataCompany.earnings_eur_y0 <= 0)

        # Prefer rows with pre-computed crisis scores; surface most distressed earnings next
        q = q.order_by(
            NorthDataCompany.crisis_score.desc().nullslast(),
            NorthDataCompany.earnings_eur_y0.asc().nullslast(),
        ).limit(_MAX_RESULTS)

        rows = db.execute(q).scalars().all()
        emit("step", {"message": f"Query complete — {len(rows)} matching company record(s) found."})

        # ── Cache miss ────────────────────────────────────────────────────
        if not rows:
            emit("step", {
                "message": (
                    "⚠ No companies found in the local dataset for these filters. "
                    "An automated import request has been dispatched to the administrator."
                )
            })
            _send_cache_miss_alert(filters, admin_email)
            emit("step", {
                "message": "Admin notified — North Data CSV import expected within 24 hours."
            })
            emit("done", {"total": 0})
            return

        # ── Stream results ────────────────────────────────────────────────
        output_fmt = filters.get("nd_output_format") or "narrative"
        for rank, row in enumerate(rows, 1):
            try:
                emit("company_analyzed", _normalize(row, rank, output_fmt))
            except Exception as exc:
                logger.warning("Normalization failed for row id=%s: %s", row.id, exc)

        emit("done", {"total": len(rows)})

    except Exception as exc:
        logger.exception("North Data search %s failed", scan_id)
        emit("error", {"message": str(exc)})

    finally:
        db.close()
        event_bus.close(scan_id)

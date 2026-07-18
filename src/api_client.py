"""
Cliente OpenRegister via requests (REST) com cache local.
API Key: OPENREGISTER_API_KEY. Cache: cache_empresas.json (anti-duplicação).
"""
from __future__ import annotations

import datetime
import json
import os
import pathlib
from pathlib import Path
from typing import Any, Optional

import requests

from .models import CompanyRaw, YearlyFinancials


BASE_URL = "https://api.openregister.de/v1"

# ── API metadata ledger (read by Streamlit UI via src/api_meta.py) ───────────
_META_PATH    = pathlib.Path("data/api_meta.json")
_LEDGER_PATH  = pathlib.Path("data/credit_ledger.json")

# Credit cost per endpoint (OpenRegister pricing, confirmed via docs)
_CREDIT_COST = {
    "POST /v1/search/company": 1,
    "GET /v1/company": 10,   # matches any GET /v1/company/{id}
}


def _track_credits(endpoint: str) -> None:
    """
    Increments tracked_used in data/credit_ledger.json by the known cost
    of the given endpoint. Atomic write. Safe to call from a subprocess.
    """
    cost = 0
    for key, c in _CREDIT_COST.items():
        if endpoint.startswith(key):
            cost = c
            break
    if cost == 0:
        return

    _LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        ledger = json.loads(_LEDGER_PATH.read_text(encoding="utf-8")) if _LEDGER_PATH.exists() else {}
    except (json.JSONDecodeError, OSError):
        ledger = {}

    ledger["tracked_used"] = int(ledger.get("tracked_used") or 0) + cost
    tmp = _LEDGER_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(ledger, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_LEDGER_PATH)


def _write_api_meta(resp: requests.Response, endpoint: str) -> None:
    """
    Extracts credit/rate-limit headers from any OpenRegister response and
    persists them to data/api_meta.json for the Streamlit UI to read.

    Called only on live network responses (never on cache hits).
    Atomic write: temp file → rename, so the reader never sees partial JSON.
    """
    h = resp.headers

    def _int(key: str) -> int | None:
        v = h.get(key) or h.get(key.lower())
        try:
            return int(v) if v is not None else None
        except (ValueError, TypeError):
            return None

    meta = {
        "api_base_url":         BASE_URL,
        "last_endpoint":        endpoint,
        "http_status":          resp.status_code,
        "last_updated_iso":     datetime.datetime.utcnow().isoformat() + "Z",
        # Rate limit headers (adjust key names after first probe if needed)
        "rate_limit_total":     _int("X-RateLimit-Limit"),
        "rate_limit_remaining": _int("X-RateLimit-Remaining"),
        "rate_limit_reset_ts":  h.get("X-RateLimit-Reset"),
        # Credit headers (if provider exposes them)
        "credits_total":        _int("X-Credits-Limit") or _int("X-Plan-Credits"),
        "credits_remaining":    _int("X-Credits-Remaining") or _int("X-Credits-Left"),
        # Raw dump for first-run discovery — remove once header names confirmed
        "_raw_headers":         dict(h),
    }

    _META_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = _META_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_META_PATH)  # atomic on POSIX; near-atomic on Windows
DEFAULT_CACHE_PATH = "cache_empresas.json"
DEFAULT_SEARCH_BATCH_SIZE = 10

# Contador para log de contato apenas nas primeiras N empresas
_contact_inspect_count = 0
_contact_inspect_max = 3


def _get_search_batch_size() -> int:
    """Lê SEARCH_BATCH_SIZE do .env (int); padrão 10 se ausente ou inválido."""
    try:
        raw = (os.getenv("SEARCH_BATCH_SIZE") or "").strip() or str(DEFAULT_SEARCH_BATCH_SIZE)
        return max(1, int(raw))
    except (ValueError, TypeError):
        return DEFAULT_SEARCH_BATCH_SIZE


def _get_target_keywords() -> list[str]:
    """
    Lê TARGET_KEYWORDS do .env (string separada por vírgulas).
    Retorna lista de palavras-chave já trimadas; lista vazia se variável ausente ou vazia.
    """
    raw = (os.getenv("TARGET_KEYWORDS") or "").strip()
    if not raw:
        return []
    return [k.strip() for k in raw.split(",") if k.strip()]


def _cents_to_eur(value: Optional[int | float]) -> Optional[float]:
    """Converte valor em centavos (API) para EUR. Retorna None se a entrada for None ou inválida."""
    if value is None:
        return None
    try:
        return float(value) / 100.0
    except (TypeError, ValueError):
        return None


def _get(obj: Any, key: str, default: Any = None) -> Any:
    """Obtém chave de dict ou atributo de objeto."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _log_contact_sample(company_id: str, data: dict[str, Any]) -> None:
    """Log de amostra de contato/gestão para inspeção (primeiras N empresas)."""
    addr = data.get("address") or {}
    address_val = addr.get("formatted_value") if isinstance(addr, dict) else getattr(addr, "formatted_value", None)
    contact = data.get("contact") or {}
    email = contact.get("email") if isinstance(contact, dict) else getattr(contact, "email", None)
    website = contact.get("website_url") if isinstance(contact, dict) else getattr(contact, "website_url", None)
    representation = data.get("representation") or []
    if not isinstance(representation, list):
        representation = []
    gestao = [r.get("name") if isinstance(r, dict) else getattr(r, "name", None) for r in representation]
    social_media = contact.get("social_media") if isinstance(contact, dict) else getattr(contact, "social_media", None)
    linkedin = social_media.get("linkedin") if isinstance(social_media, dict) else None

    print(f"--- INFO CONTATO [{company_id}] ---")
    print(f"📍 Endereço: {address_val}")
    print(f"📧 E-mail: {email}")
    print(f"🔗 Website: {website}")
    print(f"👥 Gestão: {gestao}")
    print(f"🔗 LinkedIn (contact.social_media): {'sim' if linkedin else 'não'}")


def _indicators_to_financials(indicators: Any) -> list[YearlyFinancials]:
    """
    Mapeia lista bruta da API (chave "indicators", valores em centavos)
    para list[YearlyFinancials] no formato esperado por src.models.
    """
    if not indicators:
        return []
    out: list[YearlyFinancials] = []
    for ind in indicators:
        raw = ind if isinstance(ind, dict) else {}
        if hasattr(ind, "__dict__"):
            raw = {k: getattr(ind, k, None) for k in dir(ind) if not k.startswith("_")}
        date_val = _get(ind, "date") or raw.get("date")
        if not date_val:
            continue
        year_str = str(date_val)[:4]
        try:
            year = int(year_str)
        except (TypeError, ValueError):
            continue
        if year < 2000 or year > 2030:
            continue

        balance_sheet_total = _get(ind, "balance_sheet_total") or raw.get("balance_sheet_total")
        equity = _get(ind, "equity") or raw.get("equity")
        liabilities = _get(ind, "liabilities") or raw.get("liabilities")
        cash = _get(ind, "cash") or raw.get("cash")
        pension_provisions = _get(ind, "pension_provisions") or raw.get("pension_provisions")
        materials = _get(ind, "materials") or raw.get("materials")
        net_income_cents = _get(ind, "net_income") or raw.get("net_income")
        # Optional API fields (use when present; fallback to estimates when missing)
        short_term_liabilities = _get(ind, "short_term_liabilities") or raw.get("short_term_liabilities")
        receivables = _get(ind, "receivables") or raw.get("receivables") or raw.get("trade_receivables")
        trade_payables = _get(ind, "trade_payables") or raw.get("trade_payables") or raw.get("payables")
        intangibles = _get(ind, "intangibles") or raw.get("intangibles") or raw.get("intangible_assets")
        current_assets = _get(ind, "current_assets") or raw.get("current_assets")
        other_assets = _get(ind, "other_assets") or raw.get("other_assets") or raw.get("sonstige_vermoegensgegenstaende")
        accruals = _get(ind, "accruals") or raw.get("accruals") or raw.get("rechnungsabgrenzungsposten")

        bilanz = _cents_to_eur(balance_sheet_total) or 0.0
        eigenkapital = _cents_to_eur(equity) or 0.0
        verbindlichkeiten = _cents_to_eur(liabilities) or 0.0
        kassenbestand = _cents_to_eur(cash)
        rueckstellungen = _cents_to_eur(pension_provisions) or 0.0
        vorraete = _cents_to_eur(materials) or 0.0
        net_income_eur = _cents_to_eur(net_income_cents) if (net_income_cents is not None and net_income_cents != 0) else None

        kv = _cents_to_eur(short_term_liabilities)
        if kv is None or not (kv > 0):
            kv = verbindlichkeiten * 0.5 if verbindlichkeiten else 0.0

        verbindlichkeiten_lul = _cents_to_eur(trade_payables)
        if verbindlichkeiten_lul is None:
            verbindlichkeiten_lul = 0.0

        forderungen_lul = _cents_to_eur(receivables)
        if forderungen_lul is None:
            forderungen_lul = 0.0

        umlauf = _cents_to_eur(current_assets)
        if umlauf is None or (isinstance(umlauf, (int, float)) and umlauf <= 0):
            umlauf = max(
                (kassenbestand or 0.0) + vorraete + forderungen_lul,
                bilanz * 0.4 if bilanz else 0.0,
            )
        else:
            umlauf = umlauf

        immaterielle = _cents_to_eur(intangibles)
        if immaterielle is None:
            immaterielle = 0.0

        sonstige = _cents_to_eur(other_assets)
        if sonstige is None:
            sonstige = 0.0

        rechnungsabgrenzung = _cents_to_eur(accruals)
        if rechnungsabgrenzung is None:
            rechnungsabgrenzung = 0.0

        try:
            out.append(
                YearlyFinancials(
                    year=year,
                    Bilanzsumme=max(bilanz, 0.0),
                    Eigenkapital=eigenkapital,
                    Rueckstellungen=rueckstellungen,
                    Verbindlichkeiten=verbindlichkeiten,
                    Kurzfristige_Verbindlichkeiten=kv,
                    Verbindlichkeiten_LuL=verbindlichkeiten_lul,
                    Umlaufvermoegen=umlauf,
                    Vorraete=vorraete,
                    Forderungen_LuL=forderungen_lul,
                    Kassenbestand=kassenbestand,
                    Immaterielle_Vermoegensgegenstaende=immaterielle,
                    net_income=net_income_eur,
                    Sonstige_Vermoegensgegenstaende=sonstige,
                    Rechnungsabgrenzungsposten=rechnungsabgrenzung,
                )
            )
        except Exception:
            continue
    return sorted(out, key=lambda f: f.year)


def map_api_response_to_company_raw(company_id: str, api_response: dict[str, Any]) -> Optional[CompanyRaw]:
    """
    Mapeia a resposta bruta da API (GET /v1/company/{id}) para o formato
    exato que src.models espera (mesmo que load_mock_companies retornava).
    """
    if not api_response:
        return None
    indicators = api_response.get("indicators") or []
    financials = _indicators_to_financials(indicators)
    if not financials:
        return None

    name_obj = api_response.get("name")
    if isinstance(name_obj, dict):
        name = (name_obj.get("name") or name_obj.get("value") or "").strip() or company_id
    else:
        name = (str(name_obj).strip() if name_obj else "") or company_id

    industry = "Unknown"
    industry_codes = api_response.get("industry_codes")
    if industry_codes and isinstance(industry_codes, dict):
        wz = industry_codes.get("WZ2025") or industry_codes.get("wz2025")
        if isinstance(wz, list) and wz:
            first = wz[0]
            code = first.get("code") if isinstance(first, dict) else getattr(first, "code", None)
            if code:
                industry = str(code)
    purpose_obj = api_response.get("purpose")
    if industry == "Unknown" and purpose_obj:
        purpose_str = (
            purpose_obj.get("purpose") if isinstance(purpose_obj, dict) else str(purpose_obj)
        )
        if purpose_str:
            industry = (purpose_str[:200] + "…") if len(purpose_str) > 200 else purpose_str

    try:
        last_year_net_income = financials[-1].net_income if financials else None

        # ── Contact & management ──────────────────────────────────────────────
        addr = api_response.get("address") or {}
        address_formatted = (addr.get("formatted_value") or "").strip() if isinstance(addr, dict) else ""
        representation = api_response.get("representation") or []
        if not isinstance(representation, list):
            representation = []
        management_names = []
        liquidation_date: Optional[str] = None
        for r in representation:
            item = r if isinstance(r, dict) else {}
            role = (item.get("role") or item.get("position") or getattr(r, "role", None) or getattr(r, "position", "") or "").upper()
            if "DIRECTOR" in role or "OWNER" in role or "GESCHÄFTSFÜHRER" in role.upper():
                n = (item.get("name") or getattr(r, "name", None) or "").strip()
                if n and n not in management_names:
                    management_names.append(n)
            if role == "LIQUIDATOR" and liquidation_date is None:
                sd = (item.get("start_date") or getattr(r, "start_date", None) or "").strip() or None
                if sd:
                    liquidation_date = sd
        contact = api_response.get("contact") or {}
        if not isinstance(contact, dict):
            contact = {}
        email = (contact.get("email") or "").strip() or None
        website = (contact.get("website_url") or "").strip() or None
        social_media = contact.get("social_media") or {}
        if not isinstance(social_media, dict):
            social_media = {}
        linkedin_url = (social_media.get("linkedin") or "").strip() or None

        # ── Extended metadata ─────────────────────────────────────────────────
        legal_form: Optional[str] = (api_response.get("legal_form") or "").strip() or None

        active_raw = api_response.get("active")
        active: Optional[bool] = bool(active_raw) if active_raw is not None else None

        founded_year: Optional[int] = None
        fd = api_response.get("foundation_date") or api_response.get("founded_year")
        if fd is not None:
            try:
                founded_year = int(str(fd)[:4])
                if not (1800 <= founded_year <= 2100):
                    founded_year = None
            except (ValueError, TypeError):
                founded_year = None

        status: Optional[str] = (api_response.get("status") or "").strip() or None

        publications_raw = api_response.get("publications") or api_response.get("announcements") or []
        publications: list[dict] = [p for p in publications_raw if isinstance(p, dict)]

        return CompanyRaw(
            company_id=str(company_id),
            name=name,
            industry=industry,
            health_category_expected="",
            financials=financials,
            net_income_eur=last_year_net_income,
            address_formatted=address_formatted,
            management_names=management_names,
            email=email,
            website=website,
            linkedin_url=linkedin_url,
            legal_form=legal_form,
            active=active,
            founded_year=founded_year,
            status=status,
            publications=publications,
            liquidation_date=liquidation_date,
        )
    except Exception:
        return None


class OpenRegisterClient:
    """
    Cliente da API OpenRegister com cache local (cache_empresas.json).
    Antes de chamar a API em get_company_financials, verifica o cache.
    """

    def __init__(self, api_key: Optional[str] = None, cache_path: Optional[str | Path] = None):
        self.api_key = (api_key or os.getenv("OPENREGISTER_API_KEY") or "").strip()
        if not self.api_key:
            raise ValueError(
                "OPENREGISTER_API_KEY não definida. Defina no .env ou passe api_key."
            )
        self._session = requests.Session()
        self._session.headers.update({
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        })
        self._cache_path = Path(cache_path or DEFAULT_CACHE_PATH)

    def _load_cache(self) -> dict[str, Any]:
        if not self._cache_path.exists():
            return {}
        try:
            with open(self._cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}

    def _save_cache(self, data: dict[str, Any]) -> None:
        with open(self._cache_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def search_target_companies(
        self,
        page: int = 1,
        per_page: Optional[int] = None,
        filters: Optional[dict] = None,
        keywords: Optional[list] = None,
    ) -> list[dict]:
        """
        POST /v1/search/company with a dynamically composed filter array.

        filters keys (all optional — omitting a key preserves the safe default):
          or_company_status    "active" (default) | "liquidation" | "any"
                               "active"      → {"field": "active", "value": "true"}
                               "liquidation" → {"field": "active", "value": "false"}
                               "any"         → status filter omitted entirely
          or_distress_only     bool — if True, clamps net_income max to 0 (losses only);
                               takes precedence over or_max_net_income_eur
          or_max_net_income_eur int  — EUR income cap; overrides MAX_NET_INCOME_EUR env var
                               when or_distress_only is False/absent
          or_min_revenue       float — minimum annual revenue in EUR; appended as a
                               revenue floor filter if provided
        """
        if per_page is None:
            per_page = _get_search_batch_size()
        if keywords is None:
            keywords = _get_target_keywords()

        f: dict = filters or {}
        base_filters: list[dict] = []

        # ── Status filter ─────────────────────────────────────────────────────
        # Default to "active" so existing callers that pass no filters retain
        # the previous behaviour of only seeing registered-active companies.
        status = f.get("or_company_status") or "active"
        if status == "active":
            base_filters.append({"field": "active", "value": "true"})
        elif status == "liquidation":
            base_filters.append({"field": "active", "value": "false"})
        # status == "any" → omit the field; API returns both active and inactive

        # ── Income / distress filter ──────────────────────────────────────────
        if f.get("or_distress_only"):
            # Strict losses: max net_income = 0 cents (≤ €0).
            base_filters.append({"field": "net_income", "max": "0"})
        else:
            # Configurable cap: per-scan override → env var → safe default.
            max_eur = f.get("or_max_net_income_eur")
            if max_eur is None:
                try:
                    max_eur = int(
                        (os.getenv("MAX_NET_INCOME_EUR", "1000000") or "1000000").strip()
                        or "1000000"
                    )
                except (ValueError, TypeError):
                    max_eur = 1_000_000
            base_filters.append({"field": "net_income", "max": str(max(0, int(max_eur)) * 100)})

        # ── Revenue floor filter ──────────────────────────────────────────────
        min_rev = f.get("or_min_revenue")
        if min_rev is not None:
            base_filters.append({"field": "revenue", "min": str(max(0, int(min_rev)) * 100)})

        # ── Execute search ────────────────────────────────────────────────────
        if not keywords:
            payload: dict = {
                "filters": base_filters,
                "pagination": {"page": page, "per_page": per_page},
            }
            resp = self._session.post(
                f"{BASE_URL}/search/company",
                json=payload,
                timeout=30,
            )
            resp.raise_for_status()
            _write_api_meta(resp, "POST /v1/search/company")
            _track_credits("POST /v1/search/company")
            data = resp.json()
            results = data.get("results") or data.get("data") or []
            if isinstance(results, dict):
                results = results.get("items") or results.get("results") or []
            return list(results) if isinstance(results, list) else []

        seen_ids: set[str] = set()
        merged: list[dict] = []
        for keyword in keywords:
            if len(merged) >= per_page:
                break
            payload = {
                "query": {"value": keyword},
                "filters": base_filters,
                "pagination": {"page": page, "per_page": per_page},
            }
            resp = self._session.post(
                f"{BASE_URL}/search/company",
                json=payload,
                timeout=30,
            )
            resp.raise_for_status()
            _write_api_meta(resp, "POST /v1/search/company")
            _track_credits("POST /v1/search/company")
            data = resp.json()
            results = data.get("results") or data.get("data") or []
            if isinstance(results, dict):
                results = results.get("items") or results.get("results") or []
            if not isinstance(results, list):
                continue
            for item in results:
                cid = item.get("id") or item.get("company_id") or ""
                if cid and cid not in seen_ids:
                    seen_ids.add(cid)
                    merged.append(item)
                    if len(merged) >= per_page:
                        break
        return merged[:per_page]

    def get_company_financials(self, company_id: str) -> tuple[Optional[dict], bool]:
        """
        Obtém dados da empresa (GET /v1/company/{company_id}).
        Retorna (resposta_bruta, from_cache).
        Se estiver no cache, retorna (dados, True). Senão, chama a API, salva no cache e retorna (dados, False).
        """
        global _contact_inspect_count
        cache = self._load_cache()
        if company_id in cache:
            data = cache[company_id]
            if data is not None and _contact_inspect_count < _contact_inspect_max:
                _log_contact_sample(company_id, data)
                _contact_inspect_count += 1
            return cache[company_id], True

        resp = self._session.get(
            f"{BASE_URL}/company/{company_id}",
            timeout=30,
        )
        if resp.status_code == 404:
            return None, False
        resp.raise_for_status()
        _write_api_meta(resp, f"GET /v1/company/{company_id}")
        _track_credits(f"GET /v1/company/{company_id}")
        data = resp.json()
        if _contact_inspect_count < _contact_inspect_max:
            _log_contact_sample(company_id, data)
            _contact_inspect_count += 1
        cache[company_id] = data
        self._save_cache(cache)
        return data, False

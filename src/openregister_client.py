"""
Cliente OpenRegister: obtém dados de empresas via GET /v1/company/{company_id}.
Mapeia CompanyV1 (indicators em centavos) para CompanyRaw / YearlyFinancials (EUR).
"""
from __future__ import annotations

import os
from typing import Any, Optional

from .models import CompanyRaw, YearlyFinancials


def _cents_to_eur(value: Optional[int | float]) -> float:
    """Converte valor em centavos (API) para EUR."""
    if value is None:
        return 0.0
    try:
        return float(value) / 100.0
    except (TypeError, ValueError):
        return 0.0


def _get_attr(obj: Any, key: str, default: Any = None) -> Any:
    """Obtém atributo de objeto ou chave de dict."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _indicators_to_financials(indicators: Any) -> list[YearlyFinancials]:
    """
    Converte lista de CompanyIndicator (valores em centavos) para list[YearlyFinancials].
    Indicadores: date, balance_sheet_total, equity, net_income, liabilities, cash,
    pension_provisions, materials, etc.
    """
    if not indicators:
        return []
    out: list[YearlyFinancials] = []
    for ind in indicators:
        raw = ind if isinstance(ind, dict) else {}
        if hasattr(ind, "__dict__"):
            raw = {k: getattr(ind, k, None) for k in dir(ind) if not k.startswith("_")}
        date_val = _get_attr(ind, "date") or (raw.get("date") if isinstance(raw, dict) else None)
        if not date_val:
            continue
        year_str = str(date_val)[:4]
        try:
            year = int(year_str)
        except (TypeError, ValueError):
            continue
        if year < 2000 or year > 2030:
            continue

        balance_sheet_total = _get_attr(ind, "balance_sheet_total") or (raw.get("balance_sheet_total") if isinstance(raw, dict) else None)
        equity = _get_attr(ind, "equity") or (raw.get("equity") if isinstance(raw, dict) else None)
        net_income = _get_attr(ind, "net_income") or (raw.get("net_income") if isinstance(raw, dict) else None)
        liabilities = _get_attr(ind, "liabilities") or (raw.get("liabilities") if isinstance(raw, dict) else None)
        cash = _get_attr(ind, "cash") or (raw.get("cash") if isinstance(raw, dict) else None)
        pension_provisions = _get_attr(ind, "pension_provisions") or (raw.get("pension_provisions") if isinstance(raw, dict) else None)
        materials = _get_attr(ind, "materials") or (raw.get("materials") if isinstance(raw, dict) else None)

        bilanz = _cents_to_eur(balance_sheet_total)
        eigenkapital = _cents_to_eur(equity)
        verbindlichkeiten = _cents_to_eur(liabilities)
        kassenbestand = _cents_to_eur(cash) if cash is not None else None
        rueckstellungen = _cents_to_eur(pension_provisions)
        vorraete = _cents_to_eur(materials)
        net_income_eur = _cents_to_eur(net_income) if net_income is not None else None

        umlauf = max(_cents_to_eur(cash) + vorraete, bilanz * 0.4 if bilanz else 0.0)
        kv = verbindlichkeiten * 0.5 if verbindlichkeiten else 0.0

        try:
            out.append(
                YearlyFinancials(
                    year=year,
                    Bilanzsumme=max(bilanz, 0.0),
                    Eigenkapital=eigenkapital,
                    Rueckstellungen=rueckstellungen,
                    Verbindlichkeiten=verbindlichkeiten,
                    Kurzfristige_Verbindlichkeiten=kv,
                    Verbindlichkeiten_LuL=0.0,
                    Umlaufvermoegen=umlauf,
                    Vorraete=vorraete,
                    Forderungen_LuL=0.0,
                    Kassenbestand=kassenbestand,
                    Immaterielle_Vermoegensgegenstaende=0.0,
                    net_income=net_income_eur,
                )
            )
        except Exception:
            continue
    return sorted(out, key=lambda f: f.year)


def _item_to_dict(item: Any) -> dict:
    """Converte um item de resultado (objeto ou dict) para dict com company_id, name, etc."""
    if item is None:
        return {}
    if isinstance(item, dict):
        return dict(item)
    out: dict = {}
    for key in ("company_id", "name", "country", "register_number", "register_type", "register_court", "active", "legal_form"):
        val = getattr(item, key, None)
        if val is not None:
            out[key] = val
    if not out and hasattr(item, "model_dump"):
        out = item.model_dump()
    return out


def autocomplete_companies(query: str, *, api_key: Optional[str] = None) -> list[dict]:
    """
    Pesquisa empresas por nome (GET /v1/autocomplete/company). Retorna lista de dicts com
    company_id, name e opcionalmente country, register_type, active, legal_form.
    Em caso de erro (401, 402, 429, etc.) re-levanta a exceção.
    """
    api_key = (api_key or os.getenv("OPENREGISTER_API_KEY") or "").strip()
    if not api_key:
        raise ValueError("OPENREGISTER_API_KEY não definida. Defina no .env para usar a API.")
    try:
        from openregister import Openregister
        client = Openregister(api_key=api_key)
        response = client.search.autocomplete_companies_v1(query=query)
    except Exception as e:
        raise e
    results = _get_attr(response, "results") or (response.results if hasattr(response, "results") else [])
    if not results:
        return []
    return [_item_to_dict(r) for r in results]


def company_v1_to_company_raw(company: Any) -> Optional[CompanyRaw]:
    """
    Mapeia resposta CompanyV1 (objeto ou dict) para CompanyRaw.
    company: objeto retornado por client.company.get_details_v1(company_id).
    """
    if company is None:
        return None
    cid = _get_attr(company, "id") or (company.get("id") if isinstance(company, dict) else "")
    if not cid:
        return None

    name_obj = _get_attr(company, "name") or (company.get("name") if isinstance(company, dict) else None)
    name_str = ""
    if name_obj is not None:
        if isinstance(name_obj, dict):
            name_str = (name_obj.get("name") or "").strip()
        else:
            name_str = (str(_get_attr(name_obj, "name") or "")).strip()
    if not name_str:
        name_str = str(cid)

    purpose_obj = _get_attr(company, "purpose") or (company.get("purpose") if isinstance(company, dict) else None)
    purpose_str = None
    if purpose_obj is not None:
        if isinstance(purpose_obj, dict):
            purpose_str = (purpose_obj.get("purpose") or "").strip() or None
        else:
            purpose_str = (str(_get_attr(purpose_obj, "purpose") or "")).strip() or None

    industry_codes = _get_attr(company, "industry_codes") or (company.get("industry_codes") if isinstance(company, dict) else None)
    industry = "Unknown"
    if industry_codes:
        wz = industry_codes.get("WZ2025", []) if isinstance(industry_codes, dict) else getattr(industry_codes, "WZ2025", [])
        if wz and (isinstance(wz, list) and len(wz) > 0):
            first = wz[0]
            code = first.get("code") if isinstance(first, dict) else getattr(first, "code", None)
            if code:
                industry = str(code)
    if industry == "Unknown" and purpose_str:
        industry = (purpose_str[:200] + "…") if len(purpose_str) > 200 else purpose_str

    address_obj = _get_attr(company, "address") or (company.get("address") if isinstance(company, dict) else None)
    address_str = None
    if address_obj is not None:
        if isinstance(address_obj, dict):
            address_str = (address_obj.get("formatted_value") or "").strip() or None
        else:
            address_str = (str(_get_attr(address_obj, "formatted_value") or "")).strip() or None

    contact_obj = _get_attr(company, "contact") or (company.get("contact") if isinstance(company, dict) else None)
    email = website = linkedin_url = None
    if contact_obj is not None:
        if isinstance(contact_obj, dict):
            email = (contact_obj.get("email") or "").strip() or None
            website = (contact_obj.get("website_url") or "").strip() or None
            sm = contact_obj.get("social_media") or {}
            linkedin_url = (sm.get("linkedin") or "").strip() if isinstance(sm, dict) else None
            linkedin_url = linkedin_url or None
        else:
            email = (str(_get_attr(contact_obj, "email") or "")).strip() or None
            website = (str(_get_attr(contact_obj, "website_url") or "")).strip() or None
            sm = _get_attr(contact_obj, "social_media")
            linkedin_url = (sm.get("linkedin") or "").strip() if isinstance(sm, dict) else None
            linkedin_url = linkedin_url or None

    representation = _get_attr(company, "representation") or (company.get("representation") if isinstance(company, dict) else [])
    management_names: list[str] = []
    if representation:
        rep_list = representation if isinstance(representation, list) else []
        for r in rep_list:
            item = r if isinstance(r, dict) else {}
            role = str(item.get("role") or item.get("position") or _get_attr(r, "role") or _get_attr(r, "position") or "").upper()
            n = (item.get("name") or _get_attr(r, "name") or "").strip()
            if not n:
                continue
            if "DIRECTOR" in role or "OWNER" in role or "GESCHÄFTSFÜHRER" in role:
                if n not in management_names:
                    management_names.append(n)
        if not management_names:
            for r in rep_list:
                n = (r.get("name") if isinstance(r, dict) else _get_attr(r, "name")) or ""
                n = (n or "").strip()
                if n and n not in management_names:
                    management_names.append(n)

    indicators = _get_attr(company, "indicators") or (company.get("indicators") if isinstance(company, dict) else None)
    financials = _indicators_to_financials(indicators)
    if not financials:
        return None
    last_year_net_income = financials[-1].net_income if financials else None

    try:
        return CompanyRaw(
            company_id=str(cid),
            name=name_str,
            industry=industry,
            health_category_expected="",
            financials=financials,
            net_income_eur=last_year_net_income,
            address_formatted=address_str or "",
            management_names=management_names,
            email=email,
            website=website,
            linkedin_url=linkedin_url,
        )
    except Exception:
        return None


def get_company(company_id: str, *, api_key: Optional[str] = None) -> Optional[CompanyRaw]:
    """
    Obtém uma empresa pelo company_id via OpenRegister API e converte para CompanyRaw.
    Usa OPENREGISTER_API_KEY do ambiente se api_key não for passada.
    """
    api_key = (api_key or os.getenv("OPENREGISTER_API_KEY") or "").strip()
    if not api_key:
        return None
    try:
        from openregister import Openregister
        client = Openregister(api_key=api_key)
        response = client.company.get_details_v1(company_id=company_id)
        return company_v1_to_company_raw(response)
    except Exception:
        return None

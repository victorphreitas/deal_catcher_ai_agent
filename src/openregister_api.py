"""
Cliente OpenRegister via requests (REST).
Busca: POST /v1/search/company | Detalhes: GET /v1/company/{company_id}.
"""
from __future__ import annotations

import os
from typing import Any, Optional

import requests


BASE_URL = "https://api.openregister.de/v1"


class OpenRegisterAPI:
    """Cliente para a API OpenRegister usando requests."""

    def __init__(self, api_key: Optional[str] = None):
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

    def search_companies(
        self,
        filters: Optional[list[dict]] = None,
        page: int = 1,
        per_page: int = 10,
    ) -> list[dict]:
        """
        POST /v1/search/company.
        Retorna lista de itens com company_id, name, register_court, legal_form, etc.
        """
        payload = {
            "filters": filters or [
                {"field": "net_income", "max": "100000000"},
                {"field": "active", "value": "true"},
            ],
            "pagination": {"page": page, "per_page": per_page},
        }
        resp = self._session.post(f"{BASE_URL}/search/company", json=payload, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        results = data.get("results") or data.get("data") or []
        if isinstance(results, dict):
            results = results.get("items", results.get("results", []))
        return list(results) if isinstance(results, list) else []

    def get_company_details(self, company_id: str) -> Optional[dict]:
        """
        GET /v1/company/{company_id}.
        Retorna o JSON completo; a chave 'indicators' contém o histórico financeiro.
        """
        resp = self._session.get(
            f"{BASE_URL}/company/{company_id}",
            timeout=30,
        )
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json()

    def get_company_info_and_indicators(
        self, company_id: str
    ) -> tuple[Optional[dict], list[Any]]:
        """
        Obtém detalhes da empresa e extrai a chave 'indicators'.
        Retorna (company_info, indicators).
        company_info: dict com name, register_court, legal_form, etc.
        indicators: lista do histórico financeiro (equity, liabilities, etc.).
        """
        details = self.get_company_details(company_id)
        if not details:
            return None, []

        # Extrair indicators
        indicators = details.get("indicators") or []
        if not isinstance(indicators, list):
            indicators = []

        # Montar company_info para o agente e para a UI
        name_obj = details.get("name")
        if isinstance(name_obj, dict):
            name = name_obj.get("name") or name_obj.get("value") or company_id
        else:
            name = str(name_obj) if name_obj else company_id

        company_info = {
            "company_id": company_id,
            "name": name,
            "register_court": details.get("register_court") or "",
            "legal_form": details.get("legal_form") or "",
        }
        return company_info, indicators

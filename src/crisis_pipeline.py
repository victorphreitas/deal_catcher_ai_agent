"""
Pipeline de crise: OpenRegister API + cache + agente de análise.
Para cada empresa: verifica cache → se miss, GET detalhes + LLM → salva cache → imprime UI.
"""
from __future__ import annotations

import os
from typing import Any, Optional

from dotenv import load_dotenv

from .cache_manager import CacheManager
from .crisis_agent import analyze_crisis
from .openregister_api import OpenRegisterAPI


def _format_company_block(
    name: str,
    company_id: str,
    register_court: str,
    legal_form: str,
    score: int,
    category: str,
    top_warnings: list[str],
    summary: str,
) -> str:
    """Formata um bloco de output no terminal conforme especificação."""
    lines = [
        "==================================================",
        f"🏢 Empresa: {name} | ID: {company_id}",
        f"⚖️  Tribunal: {register_court} | Forma: {legal_form}",
        f"📊 Krisen-Score: {score} - {category}",
        "🚩 Top-Warnsignale:",
        "",
    ]
    for w in top_warnings:
        lines.append(w)
    lines.append("")
    lines.append(f"💡 Zusammenfassung: {summary}")
    lines.append("==================================================")
    return "\n".join(lines)


class CrisisPipeline:
    """
    Orquestra: busca empresas → para cada company_id verifica cache →
    se existir: carrega e imprime; se não: API + analyze_crisis → salva cache → imprime.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        cache_path: str = "processed_companies.json",
    ):
        load_dotenv()
        self.api = OpenRegisterAPI(api_key=api_key)
        self.cache = CacheManager(cache_path=cache_path)

    def run(
        self,
        filters: Optional[list[dict]] = None,
        page: int = 1,
        per_page: int = 10,
    ) -> None:
        """
        Executa o pipeline: search → para cada resultado verifica cache →
        hit: imprime do cache; miss: API + analyze_crisis → salva → imprime.
        """
        companies = self.api.search_companies(filters=filters, page=page, per_page=per_page)
        if not companies:
            print("Nenhuma empresa retornada pela busca.")
            return

        for item in companies:
            company_id = item.get("id") or item.get("company_id") or ""
            if not company_id:
                continue
            self._process_company(company_id, item)

    def _process_company(self, company_id: str, search_item: Optional[dict] = None) -> None:
        """
        Para um company_id: se está no cache, imprime; senão, GET + LLM + salva + imprime.
        """
        cached = self.cache.get(company_id)
        if cached is not None:
            self._print_cached(cached)
            return

        company_info, indicators = self.api.get_company_info_and_indicators(company_id)
        if company_info is None:
            print(f"[Aviso] Detalhes não encontrados para company_id={company_id}")
            return

        analysis = analyze_crisis(company_info, indicators)
        self.cache.set_analysis(company_id, company_info, indicators, analysis)
        self._print_result(company_info, analysis)

    def _print_cached(self, record: dict[str, Any]) -> None:
        """Imprime resultado a partir do cache."""
        company_info = record.get("company_info") or {}
        analysis = record.get("analysis") or {}
        self._print_result(company_info, analysis)

    def _print_result(self, company_info: dict, analysis: dict) -> None:
        """Imprime um bloco formatado para o terminal."""
        name = company_info.get("name") or "—"
        company_id = company_info.get("company_id") or "—"
        register_court = company_info.get("register_court") or "—"
        legal_form = company_info.get("legal_form") or "—"
        score = analysis.get("score", 0)
        category = analysis.get("category") or "—"
        top_warnings = analysis.get("top_warnings") or []
        summary = analysis.get("summary") or "—"
        print(
            _format_company_block(
                name=name,
                company_id=company_id,
                register_court=register_court,
                legal_form=legal_form,
                score=score,
                category=category,
                top_warnings=top_warnings,
                summary=summary,
            )
        )

    def run_for_company_ids(self, company_ids: list[str]) -> None:
        """
        Processa uma lista fixa de company_id (útil para OPENREGISTER_COMPANY_IDS).
        Para cada id: cache check → se miss, GET + analyze_crisis → save → print.
        """
        for company_id in company_ids:
            company_id = (company_id or "").strip()
            if not company_id:
                continue
            self._process_company(company_id)

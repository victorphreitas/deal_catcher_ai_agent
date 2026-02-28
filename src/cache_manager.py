"""
Cache local para empresas já processadas (API + análise de crise).
Usa processed_companies.json: antes de GET detalhes ou LLM, verificar se company_id está no cache.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional


class CacheManager:
    """Gerencia cache em JSON (processed_companies.json) por company_id."""

    def __init__(self, cache_path: str | Path = "processed_companies.json"):
        self.cache_path = Path(cache_path)

    def _load(self) -> dict[str, Any]:
        if not self.cache_path.exists():
            return {}
        try:
            with open(self.cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}

    def _save(self, data: dict[str, Any]) -> None:
        with open(self.cache_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def get(self, company_id: str) -> Optional[dict]:
        """
        Retorna o registro em cache para company_id, ou None se não existir.
        """
        data = self._load()
        return data.get(company_id)

    def has(self, company_id: str) -> bool:
        """Verifica se company_id já está no cache."""
        return self.get(company_id) is not None

    def set(self, company_id: str, record: dict[str, Any]) -> None:
        """
        Salva no cache o resultado completo para company_id.
        record deve conter pelo menos: company_info, indicators, analysis
        (analysis: score, category, top_warnings, summary).
        """
        data = self._load()
        data[company_id] = record
        self._save(data)

    def set_analysis(
        self,
        company_id: str,
        company_info: dict,
        indicators: list,
        analysis: dict[str, Any],
    ) -> None:
        """Conveniência: salva company_info + indicators + analysis no cache."""
        self.set(
            company_id,
            {
                "company_info": company_info,
                "indicators": indicators,
                "analysis": analysis,
            },
        )

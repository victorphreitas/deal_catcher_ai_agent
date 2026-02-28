"""
Placeholder do agente "Restrukturierungs- und Bilanzanalyst".
Substitua a lógica interna por sua integração LLM real.
"""
from __future__ import annotations

import random
from typing import Any


# Categorias de crise (exatamente como pedido)
CRISIS_CATEGORIES = (
    "Stabil",
    "Angespannt",
    "Gefährdet",
    "Akute Krise",
)

# Warnsignale de exemplo para dados simulados
SAMPLE_WARNINGS = [
    "Rückläufiges Eigenkapital in den letzten 3 Jahren",
    "Liquiditätsengpass bei Fälligkeit in 12 Monaten",
    "Negative Eigenkapitalquote",
    "Überschuldung nach §19 InsO",
    "Verlust der letzten 2 Geschäftsjahre",
    "Kündigung der Kreditlinie durch Hausbank",
    "Fehlende Going-Concern-Prüfung",
    "Starke Abhängigkeit von einem Großkunden",
]


def analyze_crisis(company_info: dict[str, Any], indicators: list[Any]) -> dict[str, Any]:
    """
    Analisa situação de crise da empresa (placeholder para o agente LLM).

    Aqui você pode plugar seu agente "Restrukturierungs- und Bilanzanalyst".
    Por enquanto retorna dados simulados.

    Args:
        company_info: dict com company_id, name, register_court, legal_form, etc.
        indicators: lista do histórico financeiro (equity, liabilities, net_income, etc.)

    Returns:
        dict com:
        - score (int 0–100)
        - category (Stabil | Angespannt | Gefährdet | Akute Krise)
        - top_warnings (list[str])
        - summary (str)
    """
    # Placeholder: pontuação e categoria baseadas em len(indicators) e nome
    seed = hash(company_info.get("company_id", "") + company_info.get("name", "")) % (2**32)
    rng = random.Random(seed)
    score = rng.randint(15, 85)
    if score >= 70:
        category = "Stabil"
    elif score >= 50:
        category = "Angespannt"
    elif score >= 25:
        category = "Gefährdet"
    else:
        category = "Akute Krise"

    n_warnings = min(3, max(1, 4 - score // 25))
    top_warnings = rng.sample(SAMPLE_WARNINGS, min(n_warnings, len(SAMPLE_WARNINGS)))

    summary = (
        f"Platzhalter-Analyse: {category}. "
        f"Score {score}/100. "
        f"Hier kann später Ihr LLM-Agent die Kurzfazit-Zusammenfassung liefern."
    )

    return {
        "score": score,
        "category": category,
        "top_warnings": top_warnings,
        "summary": summary,
    }

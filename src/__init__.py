"""Deal Catcher AI Agent — cérebro: modelos, cálculo e LLM."""
from .models import CompanyRaw, YearlyFinancials, load_mock_companies
from .calculator import CompanyFinancialSummary, compute_summary, calculate_crisis_score
from .llm_brain import LLMScoreResult, analyze_company

__all__ = [
    "CompanyRaw",
    "YearlyFinancials",
    "load_mock_companies",
    "CompanyFinancialSummary",
    "compute_summary",
    "calculate_crisis_score",
    "LLMScoreResult",
    "analyze_company",
]

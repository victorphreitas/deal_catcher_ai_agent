"""Deal Catcher AI Agent — cérebro: modelos, cálculo e LLM."""
from .models import CompanyRaw, YearlyFinancials, load_mock_companies
from .calculator import CompanyFinancialSummary, compute_summary, calculate_crisis_score
from .llm_brain import LLMScoreResult, analyze_company
from .cache_manager import CacheManager
from .openregister_api import OpenRegisterAPI
from .crisis_agent import analyze_crisis
from .crisis_pipeline import CrisisPipeline
from .api_client import OpenRegisterClient, map_api_response_to_company_raw
from .email_service import send_executive_report

__all__ = [
    "CompanyRaw",
    "YearlyFinancials",
    "load_mock_companies",
    "CompanyFinancialSummary",
    "compute_summary",
    "calculate_crisis_score",
    "LLMScoreResult",
    "analyze_company",
    "CacheManager",
    "OpenRegisterAPI",
    "analyze_crisis",
    "CrisisPipeline",
    "OpenRegisterClient",
    "map_api_response_to_company_raw",
    "send_executive_report",
]

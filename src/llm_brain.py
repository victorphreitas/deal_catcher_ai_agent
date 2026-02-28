"""
Integração com LLMs como Analista de Negócios (Distressed M&A).
Roteador em cascata: Open-Source (Qwen, opcional) → Gemini → OpenAI → Fallback código.
O LLM NÃO calcula a nota: recebe Score e Categoria já calculados pelo Python e redige
apenas o relatório executivo (Pydantic ExecutiveReport ou JSON via Regex para open-source).
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Optional

from langchain_core.prompts import ChatPromptTemplate, PromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnableLambda, RunnablePassthrough
from pydantic import BaseModel, Field

from .calculator import CompanyFinancialSummary

logger = logging.getLogger(__name__)


# --- Pydantic: saída estruturada para Gemini e OpenAI ---

class ExecutiveReport(BaseModel):
    """Relatório executivo validado (structured output)."""
    executive_summary: str = Field(description="1 a 2 frases de resumo")
    top_warning_signals: list[str] = Field(
        default_factory=list,
        description="Até 5 sinais de alerta: cada item com ratio, valor, tendência e relevância",
    )
    diagnosis_solvency: str = Field(default="", description="Diagnóstico breve: solvência/equity")
    diagnosis_liquidity: str = Field(default="", description="Diagnóstico breve: estrutura de liquidez")
    diagnosis_refinancing: str = Field(default="", description="Diagnóstico breve: refinanciamento/maturidade")
    diagnosis_working_capital: str = Field(default="", description="Diagnóstico breve: capital de giro")
    diagnosis_balance_sheet_quality: str = Field(default="", description="Diagnóstico breve: qualidade do balanço")
    data_gaps: str = Field(default="", description="Aviso se faltar informação (ex.: Kassenbestand nulo)")
    next_review_steps: str = Field(
        default="",
        description="Próximos passos de revisão (ex.: verificar notas para vencimentos, subordinação, going concern)",
    )


# --- Resultado final (compatível com o restante do pipeline) ---

@dataclass
class LLMScoreResult:
    """Resultado: score e categoria do Python + relatório executivo do LLM."""
    company_id: str
    company_name: str
    score: int
    category: str
    executive_summary: str = ""
    top_warning_signals: list[str] = field(default_factory=list)
    diagnosis_solvency: str = ""
    diagnosis_liquidity: str = ""
    diagnosis_refinancing: str = ""
    diagnosis_working_capital: str = ""
    diagnosis_balance_sheet_quality: str = ""
    data_gaps: str = ""
    next_review_steps: str = ""
    ratio_overview: str = ""
    provider: str = ""
    raw_output: str = ""
    last_year_net_income_eur: Optional[float] = None
    is_profit_hidden: bool = False
    # Contato e gestão (para seção Kontakt & Management no e-mail)
    address_formatted: str = ""
    management_names: list[str] = field(default_factory=list)
    email: Optional[str] = None
    website: Optional[str] = None
    linkedin_url: Optional[str] = None

    @property
    def justification(self) -> str:
        return self.executive_summary


# --- Prompt semântico (analista Distressed M&A, Score já calculado) ---

REPORT_SYSTEM = """Você é um Analista de Negócios especializado em balanço patrimonial (HGB/IFRS) e crise empresarial (Distressed M&A).
A NOTA (Score) e a CATEGORIA já foram calculadas por um algoritmo — você NÃO deve inventar ou recalcular a nota.
Sua tarefa é redigir um relatório executivo no formato exigido, com base nos dados do balanço, na Ratio Overview e nas métricas fornecidas.

Formato de saída obrigatório:
- Executive Summary (1–2 frases)
- Score + Category (já fornecidos — apenas referir)
- Top 5 Warning Signals: cada item com ratio, valor, tendência e relevância (ex.: "Current Ratio: 0,62 (t); tendência em queda; liquidez crítica")
- Ratio Overview: use a tabela (t, t-1, t-2) fornecida nos dados
- Diagnosis em 5 partes: Solvência, Liquidez, Refinancing, Working Capital, Balance Sheet Quality (1–2 frases cada)
- Data Gaps e Next Review Steps (ex.: verificar notas para vencimentos, subordinação, going concern)

Caso o lucro líquido (Jahresergebnis) não conste nos dados fornecidos (estiver ausente ou "Não informado"), inclua nos "Próximos Passos" (next_review_steps) a recomendação de que o investidor acesse o unternehmensregister.de para obter o balanço completo (Jahresabschluss) e verificar a rentabilidade real."""

REPORT_USER = """Dados fornecidos (Score e Categoria já calculados; métricas, histórico e Ratio Overview):

Score (crise): {crisis_score}/100
Categoria: {crisis_category}

{narrative}

Redija o relatório: executive_summary; top_warning_signals (até 5 itens, cada um com ratio, valor, tendência e relevância); diagnosis_solvency, diagnosis_liquidity, diagnosis_refinancing, diagnosis_working_capital, diagnosis_balance_sheet_quality (1–2 frases cada); data_gaps; next_review_steps."""

# Para Qwen (texto livre): pedir JSON explícito
REPORT_USER_OPEN_SOURCE = REPORT_USER + """

Responda APENAS com um JSON válido, sem texto antes ou depois:
{{"executive_summary": "...", "top_warning_signals": ["...", "..."], "diagnosis_solvency": "...", "diagnosis_liquidity": "...", "diagnosis_refinancing": "...", "diagnosis_working_capital": "...", "diagnosis_balance_sheet_quality": "...", "data_gaps": "...", "next_review_steps": "..."}}"""


def _build_llm_chain() -> ReportGenerator:
    """Compatibilidade com main.py: retorna o gerenciador de LLMs (ReportGenerator)."""
    return ReportGenerator()


def _parse_executive_report_raw(raw: str) -> Optional[ExecutiveReport]:
    """Extrai JSON do texto (Regex) e retorna ExecutiveReport ou None."""
    if not raw or not raw.strip():
        return None
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return None
    s = re.sub(r"^```\w*\n?", "", match.group(0))
    s = re.sub(r"\n?```\s*$", "", s)
    try:
        obj = json.loads(s)
        summary = (obj.get("executive_summary") or "").strip()
        tws = obj.get("top_warning_signals")
        if isinstance(tws, list):
            signals = [str(x).strip() for x in tws if x][:5]
        elif isinstance(tws, str):
            signals = [tws.strip()] if tws.strip() else []
        else:
            signals = []
        # Fallback: se vier "diagnosis" único, usar nos cinco campos
        legacy_diag = (obj.get("diagnosis") or "").strip()
        def d(key: str) -> str:
            v = (obj.get(key) or "").strip()
            return v if v else legacy_diag
        return ExecutiveReport(
            executive_summary=summary,
            top_warning_signals=signals,
            diagnosis_solvency=d("diagnosis_solvency"),
            diagnosis_liquidity=d("diagnosis_liquidity"),
            diagnosis_refinancing=d("diagnosis_refinancing"),
            diagnosis_working_capital=d("diagnosis_working_capital"),
            diagnosis_balance_sheet_quality=d("diagnosis_balance_sheet_quality"),
            data_gaps=(obj.get("data_gaps") or "").strip(),
            next_review_steps=(obj.get("next_review_steps") or "").strip(),
        )
    except (json.JSONDecodeError, ValueError, TypeError, KeyError):
        return None


def _mock_report(message: str = "Erro na API externa.") -> ExecutiveReport:
    """Fallback final quando todas as APIs falham."""
    return ExecutiveReport(
        executive_summary=message,
        top_warning_signals=[],
        diagnosis_solvency="N/A",
        diagnosis_liquidity="N/A",
        diagnosis_refinancing="N/A",
        diagnosis_working_capital="N/A",
        diagnosis_balance_sheet_quality="N/A",
        data_gaps="N/A",
        next_review_steps="N/A",
    )


class ReportGenerator:
    """
    Gerenciador de LLMs com roteamento em cascata e feature flag.
    USE_OPEN_SOURCE_LLM=True: tenta Qwen (HuggingFaceEndpoint) primeiro.
    Sempre tenta Gemini (principal), depois OpenAI (fallback), depois mock.
    """

    def __init__(self) -> None:
        self._use_open_source = os.getenv("USE_OPEN_SOURCE_LLM", "false").lower() in ("true", "1", "yes")

        # --- Qwen (apenas se flag True) — ChatHuggingFace (chat_completion) para modelo instruct ---
        self._qwen_chain: Optional[Any] = None
        if self._use_open_source:
            try:
                from langchain_huggingface import ChatHuggingFace
                # Token: HUGGINGFACEHUB_API_TOKEN (padrão do pacote) ou HUGGING_FACE_HUB_TOKEN (projeto)
                hf_token = os.getenv("HUGGINGFACEHUB_API_TOKEN") or os.getenv("HUGGING_FACE_HUB_TOKEN")
                chat_llm = ChatHuggingFace.from_model_id(
                    model_id="Qwen/Qwen2.5-7B-Instruct",
                    backend="endpoint",
                    max_new_tokens=512,
                    timeout=120,
                    huggingfacehub_api_token=hf_token,
                )
                prompt = ChatPromptTemplate.from_messages([
                    ("system", REPORT_SYSTEM),
                    ("human", REPORT_USER_OPEN_SOURCE),
                ])
                def _chat_content_out(msg: Any) -> str:
                    if hasattr(msg, "content"):
                        return msg.content or ""
                    if hasattr(msg, "generations") and msg.generations:
                        return getattr(msg.generations[0].message, "content", "") or ""
                    return str(msg)
                self._qwen_chain = prompt | chat_llm | RunnableLambda(_chat_content_out)
                logger.info("ReportGenerator: Qwen (ChatHuggingFace/endpoint) configurado.")
            except Exception as e:
                logger.warning("ReportGenerator: Qwen não disponível: %s", e)
                self._qwen_chain = None

        # --- Gemini (principal produção) ---
        self._gemini_chain: Optional[Any] = None
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
            llm = ChatGoogleGenerativeAI(
                model="gemini-2.5-flash",
                temperature=0.2,
                convert_system_message_to_human=True,
            )
            structured_llm = llm.with_structured_output(ExecutiveReport)
            prompt = ChatPromptTemplate.from_messages([
                ("system", REPORT_SYSTEM),
                ("human", REPORT_USER),
            ])
            self._gemini_chain = prompt | structured_llm
            logger.info("ReportGenerator: Gemini (gemini-2.5-flash) configurado.")
        except Exception as e:
            logger.warning("ReportGenerator: Gemini não disponível: %s", e)
            self._gemini_chain = None

        # --- OpenAI (fallback final) ---
        self._openai_chain: Optional[Any] = None
        try:
            from langchain_openai import ChatOpenAI
            llm = ChatOpenAI(model="gpt-4o-mini", temperature=0.2)
            structured_llm = llm.with_structured_output(ExecutiveReport)
            prompt = ChatPromptTemplate.from_messages([
                ("system", REPORT_SYSTEM),
                ("human", REPORT_USER),
            ])
            self._openai_chain = prompt | structured_llm
            logger.info("ReportGenerator: OpenAI (gpt-4o-mini) configurado.")
        except Exception as e:
            logger.warning("ReportGenerator: OpenAI não disponível: %s", e)
            self._openai_chain = None

    def generate_report(
        self,
        crisis_score: int,
        crisis_category: str,
        narrative: str,
    ) -> tuple[ExecutiveReport, str]:
        """
        Gera o relatório executivo em cascata:
        (se flag) Qwen → Gemini → OpenAI → mock.
        Retorna (relatório, provider) com provider em ("qwen", "gemini", "openai", "mock").
        """
        payload = {
            "crisis_score": crisis_score,
            "crisis_category": crisis_category,
            "narrative": narrative,
        }

        # 1) Open-Source (Qwen) — só se flag True
        if self._use_open_source and self._qwen_chain is not None:
            try:
                raw = self._qwen_chain.invoke(payload)
                report = _parse_executive_report_raw(raw)
                if report is not None:
                    logger.info("ReportGenerator: relatório gerado por Qwen.")
                    return report, "qwen"
            except (json.JSONDecodeError, Exception) as e:
                logger.warning("ReportGenerator: Qwen falhou (%s), indo para Gemini.", e)

        # 2) Gemini
        if self._gemini_chain is not None:
            try:
                report = self._gemini_chain.invoke(payload)
                logger.info("ReportGenerator: relatório gerado por Gemini.")
                return report, "gemini"
            except Exception as e:
                logger.warning("ReportGenerator: Gemini falhou (%s), indo para OpenAI.", e)

        # 3) OpenAI
        if self._openai_chain is not None:
            try:
                report = self._openai_chain.invoke(payload)
                logger.info("ReportGenerator: relatório gerado por OpenAI.")
                return report, "openai"
            except Exception as e:
                logger.warning("ReportGenerator: OpenAI falhou (%s), usando fallback código.", e)

        # 4) Fallback código
        logger.info("ReportGenerator: relatório gerado por mock (fallback).")
        return _mock_report(), "mock"


def analyze_company(
    summary: CompanyFinancialSummary,
    chain=None,
) -> LLMScoreResult:
    """
    Gera o relatório executivo via ReportGenerator (roteamento em cascata)
    e retorna LLMScoreResult com score/categoria do Python e relatório do LLM.
    """
    if chain is None:
        chain = ReportGenerator()
    if not isinstance(chain, ReportGenerator):
        # Compatibilidade: se passaram um chain antigo, usar ReportGenerator
        chain = ReportGenerator()

    report, provider = chain.generate_report(
        crisis_score=summary.crisis_score,
        crisis_category=summary.crisis_category,
        narrative=summary.narrative,
    )

    return LLMScoreResult(
        company_id=summary.company_id,
        company_name=summary.name,
        score=summary.crisis_score,
        category=summary.crisis_category,
        executive_summary=report.executive_summary,
        top_warning_signals=report.top_warning_signals,
        diagnosis_solvency=report.diagnosis_solvency,
        diagnosis_liquidity=report.diagnosis_liquidity,
        diagnosis_refinancing=report.diagnosis_refinancing,
        diagnosis_working_capital=report.diagnosis_working_capital,
        diagnosis_balance_sheet_quality=report.diagnosis_balance_sheet_quality,
        data_gaps=report.data_gaps,
        next_review_steps=report.next_review_steps,
        ratio_overview=summary.ratio_overview,
        provider=provider,
        raw_output="",
        is_profit_hidden=False,
        address_formatted=getattr(summary, "address_formatted", "") or "",
        management_names=getattr(summary, "management_names", None) or [],
        email=getattr(summary, "email", None),
        website=getattr(summary, "website", None),
        linkedin_url=getattr(summary, "linkedin_url", None),
    )

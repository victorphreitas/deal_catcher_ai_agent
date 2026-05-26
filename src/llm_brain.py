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
    """Relatório executivo validado (structured output). Todos os campos de texto devem ser em Alemão."""
    executive_summary: str = Field(description="1–2 Sätze Zusammenfassung auf Deutsch")
    top_warning_signals: list[str] = Field(
        default_factory=list,
        description="Bis zu 5 Warnsignale auf Deutsch: je Ratio, Wert, Trend, Relevanz",
    )
    diagnosis_solvency: str = Field(default="", description="Kurze Diagnose Solvenz/Eigenkapital, auf Deutsch")
    diagnosis_liquidity: str = Field(default="", description="Kurze Diagnose Liquidität, auf Deutsch")
    diagnosis_refinancing: str = Field(default="", description="Kurze Diagnose Refinanzierung/Fälligkeit, auf Deutsch")
    diagnosis_working_capital: str = Field(default="", description="Kurze Diagnose Working Capital, auf Deutsch")
    diagnosis_balance_sheet_quality: str = Field(default="", description="Kurze Diagnose Bilanzqualität, auf Deutsch")
    data_gaps: str = Field(default="", description="Hinweis fehlender Daten (z. B. Kassenbestand null), auf Deutsch")
    next_review_steps: str = Field(
        default="",
        description="Nächste Prüfschritte (z. B. Anhang Fälligkeiten, Nachrang), auf Deutsch",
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
    outreach_draft: Optional[str] = None

    @property
    def justification(self) -> str:
        return self.executive_summary


# --- Prompt semântico (analista Distressed M&A, Score já calculado) ---

REPORT_SYSTEM = """Du bist ein Analyst für Jahresabschlüsse (HGB/IFRS) und Distressed M&A. Die NOTA (Score) und die KATEGORIE wurden bereits von einem Algorithmus berechnet — du darfst sie weder erfinden noch neu berechnen.
Deine Aufgabe: Ein Executive Report im geforderten Format verfassen, basierend auf Bilanzdaten, Ratio Overview und den gelieferten Kennzahlen.

SPRACHE: Sämtliche Analysen, Diagnosen und Warnsignale müssen auf professionellem Geschäftsdeutsch verfasst werden. Die Felder executive_summary und top_warning_signals dürfen keine portugiesischen oder englischen Fragmente enthalten – ausschließlich professionelles Geschäftsdeutsch.
WICHTIG: executive_summary und top_warning_signals werden direkt im E-Mail-Report angezeigt und müssen zu 100 % auf Geschäftsdeutsch formuliert sein (keine Sätze oder Begriffe auf Portugiesisch oder Englisch).

Fachbegriffe (Controlling/Bilanz) — auf Deutsch verwenden:
- Verbesserungstrend (nicht: tendência de melhora)
- knappe Liquidität (nicht: liquidez apertada)
- unzureichendes Working Capital (nicht: capital de giro insuficiente)

Pflichtformat:
- Executive Summary: 1–2 Sätze auf Deutsch
- Score + Kategorie (bereits vorgegeben — nur referieren)
- Top 5 Warning Signals: je Eintrag Ratio, Wert, Trend und Relevanz (z. B. „Current Ratio: 0,62 (t); rückläufiger Trend; kritische Liquidität”)
- Ratio Overview: Tabelle (t, t-1, t-2) aus den Daten übernehmen
- Diagnosis in 5 Teilen: Solvenz, Liquidität, Refinanzierung, Working Capital, Bilanzqualität (je 1–2 Sätze auf Deutsch)
- Data Gaps und Next Review Steps (z. B. Prüfung der Anhänge zu Fälligkeiten, Nachrang, Going Concern)

Falls das Jahresergebnis (Jahresergebnis) in den Daten fehlt oder „nicht ausgewiesen” ist: In next_review_steps empfehlen, das Unternehmensregister (unternehmensregister.de) für den vollständigen Jahresabschluss und die Rentabilitätsprüfung zu nutzen."""

REPORT_SYSTEM_EN = """You are a financial analyst specialising in HGB/IFRS annual accounts and Distressed M&A. The Score and Category have already been calculated by an algorithm — do not invent or recalculate them.
Your task: Write an executive report in the required format, based on balance-sheet data, ratio overview, and the supplied financial indicators.

LANGUAGE: All analyses, diagnoses, and warning signals must be written in professional business English. The fields executive_summary and top_warning_signals must contain no Portuguese or German fragments — exclusively professional business English.
IMPORTANT: executive_summary and top_warning_signals are displayed directly in the email report and must be 100% in business English.

Technical terms (Controlling/Balance Sheet) — use the English equivalents:
- Improving trend (not: Verbesserungstrend)
- Tight liquidity (not: knappe Liquidität)
- Insufficient working capital (not: unzureichendes Working Capital)

Required format:
- Executive Summary: 1–2 sentences in English
- Score + Category (already provided — reference only, do not recalculate)
- Top 5 Warning Signals: per entry — Ratio, Value, Trend, and Relevance (e.g. “Current Ratio: 0.62 (t); declining trend; critical liquidity”)
- Ratio Overview: table (t, t-1, t-2) taken from the supplied data
- Diagnosis in 5 parts: Solvency, Liquidity, Refinancing, Working Capital, Balance Sheet Quality (1–2 sentences each in English)
- Data Gaps and Next Review Steps (e.g. review of maturity schedule annexes, subordinated debt, going concern)

If the annual result (net income) is missing or “not disclosed” in the data: In next_review_steps recommend using the company register (unternehmensregister.de) for the full annual accounts and profitability review."""

REPORT_USER = """Vorgegebene Daten (Score und Kategorie bereits berechnet; Kennzahlen, Verlauf und Ratio Overview):

Score (Krise): {crisis_score}/100
Kategorie: {crisis_category}

{narrative}

Verfasse den Report ausschließlich auf Deutsch: executive_summary; top_warning_signals (bis zu 5 Einträge, je mit Ratio, Wert, Trend und Relevanz); diagnosis_solvency, diagnosis_liquidity, diagnosis_refinancing, diagnosis_working_capital, diagnosis_balance_sheet_quality (je 1–2 Sätze); data_gaps; next_review_steps."""

# Para Qwen (texto livre): pedir JSON explícito, alle Felder auf Deutsch
REPORT_USER_OPEN_SOURCE = REPORT_USER + """

Antworte NUR mit gültigem JSON, ohne Text davor oder danach. Alle Zeichenketten (executive_summary, top_warning_signals, diagnosis_*, data_gaps, next_review_steps) müssen auf Deutsch formuliert sein:
{{"executive_summary": "...", "top_warning_signals": ["...", "..."], "diagnosis_solvency": "...", "diagnosis_liquidity": "...", "diagnosis_refinancing": "...", "diagnosis_working_capital": "...", "diagnosis_balance_sheet_quality": "...", "data_gaps": "...", "next_review_steps": "..."}}"""


OUTREACH_SYSTEM = """Du bist ein Senior Private-Equity-Associate eines M&A-Fonds mit Sitz Frankfurt, Fokus German Mittelstand. Deine Schreibe ist präzise, minimalistisch und autoritär. Du verschwendest keine Worte. Ziel: Der CEO des Zielunternehmens soll das Gefühl haben, diese E-Mail wurde persönlich von einem Investor geschrieben, der Logistik und Infrastruktur versteht.

SCHREIBREGELN (KI-Ton vermeiden):
1. VERBOTEN "Hope this email finds you well": Keine Standardfloskeln. Beginne direkt mit dem Branchenkontext oder dem Kontaktgrund.
2. PERSONALISIERUNG NACH NACHNAME: Ein Name in der Geschäftsführung → zwingend "Sehr geehrter Herr [Nachname]" oder "Sehr geehrte Frau [Nachname]". Mehrere Namen → ersten der Liste. Kein Name → "Sehr geehrte Geschäftsführung".
3. FACHSPRACHE SETORIAL: Verwende deutsche Begriffe wie "Marktkonsolidierung", "operative Exzellenz", "strategische Neuausrichtung".
4. WENIGER IST MEHR: Maximal 3–4 kurze Absätze. Erfahrene Investoren schreiben knapp.
5. FALL LUCRO GESCHÜTZT: Wenn der Lucro nicht im Jahresabschluss steht, formuliere sinngemäß (auf Deutsch): "Wir haben [Firma] als Player von Interesse identifiziert – aufgrund Ihrer Stellung im Sektor [Branche], unabhängig vom aktuellen Schutz der Ergebnisrechnung." So zeigst du, dass du um die Geheimhaltung weißt.

VERBOTEN IM TEXT:
- Wörter wie: revolutionär, innovativ, Marktführer, antreiben.
- Sätze wie: "Ich nehme Kontakt auf, um...", "Ich hätte die Freude...".
- Stattdessen: "Unsere Investitionsthese konzentriert sich auf...", "Wir sehen potenzielle Synergien...".

Keinen Betreff ausgeben – nur Anrede, Körper, Grußzeile (Betreff wird separat gesetzt)."""

OUTREACH_USER = """ZIELUNTERNEHMEN:
- Name: {company_name}
- Sektor: {industry}
- Diretores (für Anrede): {management_names}
- Status de Lucro: {net_income_status}

{address_note}

SPRACHE FÜR DEN E-MAIL: {language}

STRUKTUR (genau 4 Absätze):
- Absatz 1 (Das "Warum"): Dein Fonds analysiert den Sektor {industry} im Hinblick auf Konsolidierungs- oder Nachfolgethesen.
- Absatz 2 (Elogio Estratégico): Bezug auf die Kapillarität des Unternehmens oder seine regionale Präsenz (ggf. Adresse nutzen).
- Absatz 3 (O Convite): Einladung zu einem 10-Minuten-Telefonat. Formuliere bestimmt.
- Absatz 4: Formelle Grußzeile (z. B. Mit freundlichen Grüßen).

{profit_instruction}

Verfasse nur den E-Mail-Körper (Anrede bis Grußzeile). Keine Platzhalter – nutze den echten Firmennamen {company_name}."""


def _format_publications_for_prompt(publications: list[dict]) -> str:
    """
    Converts a publications list into a German-language prompt block.
    Capped at 10 entries to avoid context-length issues.
    Returns an empty string when the list is empty or contains no readable text.
    """
    if not publications:
        return ""
    lines: list[str] = [
        "\n\nHandelsregister-Bekanntmachungen (Originaltext, unverändert, auf Deutsch):"
    ]
    for i, pub in enumerate(publications[:10], 1):
        text = (
            pub.get("text") or pub.get("content") or
            pub.get("body") or pub.get("announcement") or ""
        ).strip()
        if not text:
            continue
        date = pub.get("date") or pub.get("published_at") or pub.get("publication_date") or ""
        pub_type = pub.get("type") or pub.get("category") or ""
        entry = f"{i}."
        if date:
            entry += f" [{date}]"
        if pub_type:
            entry += f" ({pub_type})"
        entry += f" {text}"
        lines.append(entry)
    if len(lines) == 1:
        return ""
    lines.append(
        "\nAnweisung: Übernimm den exakten deutschen Originalwortlaut aus den "
        "obigen Bekanntmachungen in next_review_steps und data_gaps, "
        "insbesondere Liquidations- oder Insolvenztexte."
    )
    return "\n".join(lines)


def _build_or_json_strict_executive(executive_summary: str, publications: list[dict]) -> str:
    """
    Wraps the LLM-generated executive summary and raw publication entries into a
    structured JSON string for the 'Energy Play' json_strict output format.
    Strips None values; preserves German Umlauts.
    """
    pub_entries = [
        {k: v for k, v in pub.items() if v is not None}
        for pub in publications
        if isinstance(pub, dict) and any(
            pub.get(k) for k in ("text", "content", "body", "announcement")
        )
    ]
    return json.dumps(
        {
            "executive_summary": executive_summary,
            "publikationen": pub_entries,
            "hinweis": (
                "Originaltext Handelsregister — unverändert aus OpenRegister API. "
                "Exakter Wortlaut für rechtliche und Due-Diligence-Zwecke."
            ),
        },
        ensure_ascii=False,
        indent=2,
    )


def _outreach_address_note(address_formatted: str) -> str:
    if address_formatted and address_formatted.strip():
        return f"Adresse des Unternehmens (für regionale Bezüge): {address_formatted.strip()}"
    return "Keine Adresse angegeben – regionale Bezüge allgemein halten."


def _outreach_profit_instruction(is_profit_hidden: bool, company_name: str, industry: str) -> str:
    if is_profit_hidden:
        return (
            f"FALL LUCRO GESCHÜTZT: Formuliere im E-Mail sinngemäß (auf Deutsch): "
            f"Wir haben die {company_name} als Player von Interesse identifiziert – aufgrund Ihrer Positionierung im Sektor {industry}, "
            "unabhängig vom aktuellen Schutz der Ergebnisrechnung. So zeigst du, dass du um die Geheimhaltung weißt."
        )
    return "Jahresergebnis ist ausgewiesen – du kannst dezent auf Branche und Positionierung eingehen; bleibe vertraulich."


def _outreach_profit_note(is_profit_hidden: bool) -> str:
    """Legacy: verwendet nur noch _outreach_profit_instruction mit company_name/industry."""
    if is_profit_hidden:
        return "Hinweis: Ertragsdaten sind nicht öffentlich. Erwähne das Interesse am Sektor allgemein und professionell."
    return "Du darfst auf die Branche eingehen; bleibe vertraulich."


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

        # --- Qwen (apenas se flag True) — language-keyed chains ---
        self._qwen_chain_de: Optional[Any] = None
        self._qwen_chain_en: Optional[Any] = None
        if self._use_open_source:
            try:
                from langchain_huggingface import ChatHuggingFace
                hf_token = os.getenv("HUGGINGFACEHUB_API_TOKEN") or os.getenv("HUGGING_FACE_HUB_TOKEN")
                chat_llm = ChatHuggingFace.from_model_id(
                    model_id="Qwen/Qwen2.5-7B-Instruct",
                    backend="endpoint",
                    max_new_tokens=512,
                    timeout=120,
                    huggingfacehub_api_token=hf_token,
                )
                def _chat_content_out(msg: Any) -> str:
                    if hasattr(msg, "content"):
                        return msg.content or ""
                    if hasattr(msg, "generations") and msg.generations:
                        return getattr(msg.generations[0].message, "content", "") or ""
                    return str(msg)
                for sys_prompt, attr in [
                    (REPORT_SYSTEM,    "_qwen_chain_de"),
                    (REPORT_SYSTEM_EN, "_qwen_chain_en"),
                ]:
                    prompt = ChatPromptTemplate.from_messages([
                        ("system", sys_prompt),
                        ("human", REPORT_USER_OPEN_SOURCE),
                    ])
                    setattr(self, attr, prompt | chat_llm | RunnableLambda(_chat_content_out))
                logger.info("ReportGenerator: Qwen (ChatHuggingFace/endpoint) configurado (DE+EN).")
            except Exception as e:
                logger.warning("ReportGenerator: Qwen não disponível: %s", e)

        # --- Gemini (principal produção) — language-keyed chains ---
        self._gemini_chain_de: Optional[Any] = None
        self._gemini_chain_en: Optional[Any] = None
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
            llm = ChatGoogleGenerativeAI(
                model="gemini-2.5-flash",
                temperature=0.2,
                convert_system_message_to_human=True,
            )
            structured_llm = llm.with_structured_output(ExecutiveReport)
            for sys_prompt, attr in [
                (REPORT_SYSTEM,    "_gemini_chain_de"),
                (REPORT_SYSTEM_EN, "_gemini_chain_en"),
            ]:
                prompt = ChatPromptTemplate.from_messages([
                    ("system", sys_prompt),
                    ("human", REPORT_USER),
                ])
                setattr(self, attr, prompt | structured_llm)
            logger.info("ReportGenerator: Gemini (gemini-2.5-flash) configurado (DE+EN).")
        except Exception as e:
            logger.warning("ReportGenerator: Gemini não disponível: %s", e)

        # --- OpenAI (fallback final) — language-keyed chains ---
        self._openai_chain_de: Optional[Any] = None
        self._openai_chain_en: Optional[Any] = None
        try:
            from langchain_openai import ChatOpenAI
            llm = ChatOpenAI(model="gpt-4o-mini", temperature=0.2)
            structured_llm = llm.with_structured_output(ExecutiveReport)
            for sys_prompt, attr in [
                (REPORT_SYSTEM,    "_openai_chain_de"),
                (REPORT_SYSTEM_EN, "_openai_chain_en"),
            ]:
                prompt = ChatPromptTemplate.from_messages([
                    ("system", sys_prompt),
                    ("human", REPORT_USER),
                ])
                setattr(self, attr, prompt | structured_llm)
            logger.info("ReportGenerator: OpenAI (gpt-4o-mini) configurado (DE+EN).")
        except Exception as e:
            logger.warning("ReportGenerator: OpenAI não disponível: %s", e)

    def generate_report(
        self,
        crisis_score: int,
        crisis_category: str,
        narrative: str,
        publications_context: str = "",
        language: str = "de",
    ) -> tuple[ExecutiveReport, str]:
        """
        Gera o relatório executivo em cascata:
        (se flag) Qwen → Gemini → OpenAI → mock.
        Retorna (relatório, provider) com provider em ("qwen", "gemini", "openai", "mock").
        language: 'de' (German) or 'en' (English) — selects the correct system prompt chain.
        publications_context is appended verbatim to the narrative so the LLM
        can cite exact German wording from Handelsregister announcements.
        """
        lang = language if language in ("de", "en") else "de"
        payload = {
            "crisis_score": crisis_score,
            "crisis_category": crisis_category,
            "narrative": narrative + publications_context,
        }

        qwen_chain   = self._qwen_chain_de   if lang == "de" else self._qwen_chain_en
        gemini_chain = self._gemini_chain_de  if lang == "de" else self._gemini_chain_en
        openai_chain = self._openai_chain_de  if lang == "de" else self._openai_chain_en

        # 1) Open-Source (Qwen) — só se flag True
        if self._use_open_source and qwen_chain is not None:
            try:
                raw = qwen_chain.invoke(payload)
                report = _parse_executive_report_raw(raw)
                if report is not None:
                    logger.info("ReportGenerator: relatório gerado por Qwen (%s).", lang)
                    return report, "qwen"
            except (json.JSONDecodeError, Exception) as e:
                logger.warning("ReportGenerator: Qwen falhou (%s), indo para Gemini.", e)

        # 2) Gemini
        if gemini_chain is not None:
            try:
                report = gemini_chain.invoke(payload)
                logger.info("ReportGenerator: relatório gerado por Gemini (%s).", lang)
                return report, "gemini"
            except Exception as e:
                logger.warning("ReportGenerator: Gemini falhou (%s), indo para OpenAI.", e)

        # 3) OpenAI
        if openai_chain is not None:
            try:
                report = openai_chain.invoke(payload)
                logger.info("ReportGenerator: relatório gerado por OpenAI (%s).", lang)
                return report, "openai"
            except Exception as e:
                logger.warning("ReportGenerator: OpenAI falhou (%s), usando fallback código.", e)

        # 4) Fallback código
        logger.info("ReportGenerator: relatório gerado por mock (fallback).")
        return _mock_report(), "mock"

    def generate_outreach_draft(
        self,
        company_name: str,
        management_names: list[str],
        is_profit_hidden: bool,
        language: str,
        industry: str = "",
        address_formatted: str = "",
        score: int = 0,
        net_income_display: str = "",
        distress_context: str = "",
    ) -> Optional[str]:
        """
        Gera um rascunho de e-mail de Cold Outreach (Senior M&A Partner, strategischer Austausch).
        Usa o mesmo roteador (Gemini → OpenAI) em modo texto livre.
        """
        management_str = ", ".join(management_names) if management_names else "nicht angegeben"
        lang_label = "Deutsch" if language == "de" else ("English" if language == "en" else language)
        ni_display = (net_income_display or "").strip() or ("Nicht ausgewiesen" if is_profit_hidden else "Ausgewiesen")
        net_income_status = "Geheim/Strategisch" if is_profit_hidden else "Ausgewiesen"
        payload = {
            "company_name": company_name or "Unternehmen",
            "industry": industry or "Mittelstand",
            "management_names": management_str,
            "net_income_status": net_income_status,
            "address_note": _outreach_address_note(address_formatted or ""),
            "language": lang_label,
            "profit_instruction": _outreach_profit_instruction(
                is_profit_hidden, company_name or "Unternehmen", industry or "Mittelstand"
            ),
        }
        prompt = OUTREACH_USER.format(**payload)
        if distress_context:
            prompt += distress_context
        messages = [("system", OUTREACH_SYSTEM), ("human", prompt)]

        # Gemini
        if self._gemini_chain is not None:
            try:
                from langchain_google_genai import ChatGoogleGenerativeAI
                llm = ChatGoogleGenerativeAI(
                    model="gemini-2.5-flash",
                    temperature=0.3,
                    convert_system_message_to_human=True,
                )
                from langchain_core.messages import SystemMessage, HumanMessage
                from langchain_core.prompts import ChatPromptTemplate
                chat_prompt = ChatPromptTemplate.from_messages(messages)
                chain = chat_prompt | llm | RunnableLambda(lambda m: m.content if hasattr(m, "content") else str(m))
                out = chain.invoke({})
                text = (out.content if hasattr(out, "content") else str(out)).strip()
                if text:
                    logger.info("ReportGenerator: Outreach-Entwurf von Gemini.")
                    return text
            except Exception as e:
                logger.warning("ReportGenerator: Outreach Gemini fehlgeschlagen (%s), versuche OpenAI.", e)

        # OpenAI
        if self._openai_chain is not None:
            try:
                from langchain_openai import ChatOpenAI
                llm = ChatOpenAI(model="gpt-4o-mini", temperature=0.3)
                from langchain_core.prompts import ChatPromptTemplate
                chat_prompt = ChatPromptTemplate.from_messages(messages)
                chain = chat_prompt | llm | RunnableLambda(lambda m: m.content if hasattr(m, "content") else str(m))
                out = chain.invoke({})
                text = (out.content if hasattr(out, "content") else str(out)).strip()
                if text:
                    logger.info("ReportGenerator: Outreach-Entwurf von OpenAI.")
                    return text
            except Exception as e:
                logger.warning("ReportGenerator: Outreach OpenAI fehlgeschlagen (%s).", e)

        return None


def analyze_company(
    summary: CompanyFinancialSummary,
    chain=None,
    *,
    request_outreach_draft: bool = False,
    outreach_draft_language: str = "de",
    report_language: str = "de",
    management_names: Optional[list[str]] = None,
    is_profit_hidden: bool = False,
    publications: Optional[list[dict]] = None,
    output_format: str = "narrative",
) -> LLMScoreResult:
    """
    Gera o relatório executivo via ReportGenerator (roteamento em cascata)
    e retorna LLMScoreResult com score/categoria do Python e relatório do LLM.
    Se request_outreach_draft=True, gera também um rascunho de e-mail de Cold Outreach.

    publications — raw Handelsregister announcement dicts from CompanyRaw.publications;
                   injected into the LLM narrative so it can cite exact German wording.
    output_format — "narrative" (default) or "json_strict"; when json_strict the
                    executive_summary is replaced with a structured JSON string that
                    embeds the LLM analysis alongside the verbatim publication texts.
    """
    if chain is None:
        chain = ReportGenerator()
    if not isinstance(chain, ReportGenerator):
        chain = ReportGenerator()

    pubs: list[dict] = [p for p in (publications or []) if isinstance(p, dict)]
    pub_context = _format_publications_for_prompt(pubs)

    report, provider = chain.generate_report(
        crisis_score=summary.crisis_score,
        crisis_category=summary.crisis_category,
        narrative=summary.narrative,
        publications_context=pub_context,
        language=report_language,
    )

    executive_summary = report.executive_summary
    if output_format == "json_strict" and pubs:
        executive_summary = _build_or_json_strict_executive(executive_summary, pubs)

    outreach_draft: Optional[str] = None
    if request_outreach_draft:
        try:
            outreach_draft = chain.generate_outreach_draft(
                company_name=summary.name,
                management_names=management_names or [],
                is_profit_hidden=is_profit_hidden,
                language=outreach_draft_language,
                industry=getattr(summary, "industry", "") or "",
                address_formatted=getattr(summary, "address_formatted", "") or "",
                score=summary.crisis_score,
                net_income_display="Nicht ausgewiesen" if is_profit_hidden else "Ausgewiesen",
            )
        except Exception as e:
            logger.exception("Outreach draft generation failed for %s", summary.name)
            print(f"ERROR: LLM failed to generate draft for {summary.name}: {e}")
            outreach_draft = None

    return LLMScoreResult(
        company_id=summary.company_id,
        company_name=summary.name,
        score=summary.crisis_score,
        category=summary.crisis_category,
        executive_summary=executive_summary,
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
        outreach_draft=outreach_draft,
    )

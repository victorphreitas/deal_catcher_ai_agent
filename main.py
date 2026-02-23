#!/usr/bin/env python3
"""
Deal Catcher AI Agent — Cérebro (Distressed M&A, apenas Balanço).
Carrega mock_data.json (balanço patrimonial), calcula o Crisis Score (0–100) de forma
determinística em Python e usa o LLM apenas para redigir o relatório executivo.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.models import load_mock_companies
from src.calculator import compute_summary
from src.llm_brain import analyze_company, _build_llm_chain


def main() -> None:
    mock_path = ROOT / "mock_data.json"
    print("Carregando mock_data.json (balanço patrimonial)...")
    companies = load_mock_companies(mock_path)
    print(f"  → {len(companies)} empresas carregadas.\n")

    print("Calculando Crisis Score (0–100) por algoritmo — apenas balanço...")
    summaries = [compute_summary(c) for c in companies]
    print("  → Resumos e scores calculados.\n")

    print("Inicializando LLM (DragonLLM/Llama-Open-Finance-8B)...")
    try:
        chain = _build_llm_chain()
    except Exception as e:
        print(f"Erro ao carregar o modelo: {e}")
        print("Dica: coloque o token em .env (HUGGING_FACE_HUB_TOKEN). Ver docs/HUGGINGFACE_LOGIN.md.")
        raise

    print("Redigindo relatório executivo por empresa (LLM = analista; score já definido pelo Python)...\n")
    results = []
    for i, summary in enumerate(summaries, 1):
        print(f"  [{i}/{len(summaries)}] {summary.name} (Score {summary.crisis_score} — {summary.crisis_category})...")
        result = analyze_company(summary, chain=chain)
        results.append(result)

    # Ordenar: maior score = maior crise (Acute Crisis primeiro)
    results.sort(key=lambda r: r.score, reverse=True)

    print("\n" + "=" * 80)
    print("RANKING FINAL — Crisis Score (apenas balanço) + Relatório Executivo")
    print("=" * 80)
    for rank, r in enumerate(results, 1):
        print(f"\n  #{rank}  {r.company_name} ({r.company_id})")
        print(f"       Score: {r.score}/100 — {r.category}")
        if r.provider:
            print(f"       Provider: {r.provider}")
        print(f"       Resumo: {r.executive_summary}")
        if r.top_warning_signals:
            print("       Sinais de alerta:")
            for s in r.top_warning_signals:
                print(f"         - {s}")
        if r.ratio_overview:
            print("       Ratio Overview (t, t-1, t-2):")
            for line in r.ratio_overview.strip().split("\n"):
                print(f"         {line}")
        print("       Diagnóstico:")
        print(f"         Solvência: {r.diagnosis_solvency}")
        print(f"         Liquidez: {r.diagnosis_liquidity}")
        print(f"         Refinanciamento: {r.diagnosis_refinancing}")
        print(f"         Capital de giro: {r.diagnosis_working_capital}")
        print(f"         Qualidade do balanço: {r.diagnosis_balance_sheet_quality}")
        if r.data_gaps:
            print(f"       Lacunas: {r.data_gaps}")
        if r.next_review_steps:
            print(f"       Próximos passos: {r.next_review_steps}")
    print("\n" + "=" * 80)


if __name__ == "__main__":
    main()

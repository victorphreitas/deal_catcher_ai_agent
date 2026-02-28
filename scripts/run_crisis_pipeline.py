#!/usr/bin/env python3
"""
Executa o pipeline de crise (OpenRegister + cache + agente).
Uso:
  python scripts/run_crisis_pipeline.py              # busca via POST search (filters padrão)
  python scripts/run_crisis_pipeline.py --ids ID1 ID2  # processa IDs específicos
  OPENREGISTER_COMPANY_IDS=id1,id2 python scripts/run_crisis_pipeline.py  # IDs do .env
"""
from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv

# Permitir import do pacote src a partir da raiz do projeto
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv()

from src.crisis_pipeline import CrisisPipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="Pipeline de crise OpenRegister + Agente")
    parser.add_argument(
        "--ids",
        nargs="*",
        help="Lista de company_id para processar (sobrescreve busca)",
    )
    parser.add_argument(
        "--cache",
        default="processed_companies.json",
        help="Caminho do arquivo de cache JSON (default: processed_companies.json)",
    )
    parser.add_argument(
        "--page",
        type=int,
        default=1,
        help="Página da busca (default: 1)",
    )
    parser.add_argument(
        "--per-page",
        type=int,
        default=10,
        help="Resultados por página (default: 10)",
    )
    args = parser.parse_args()

    company_ids_from_env = os.getenv("OPENREGISTER_COMPANY_IDS")
    if args.ids:
        company_ids = [i.strip() for i in args.ids if (i or "").strip()]
    elif company_ids_from_env:
        company_ids = [i.strip() for i in company_ids_from_env.split(",") if i.strip()]
    else:
        company_ids = []

    try:
        pipeline = CrisisPipeline(cache_path=args.cache)
    except ValueError as e:
        print(f"Erro: {e}")
        sys.exit(1)

    if company_ids:
        pipeline.run_for_company_ids(company_ids)
    else:
        pipeline.run(page=args.page, per_page=args.per_page)


if __name__ == "__main__":
    main()

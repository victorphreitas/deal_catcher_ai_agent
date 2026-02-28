#!/usr/bin/env python3
"""
Valida a API OpenRegister sem LLM: autocomplete + company details + mapeamento para CompanyRaw.
Uso: python scripts/validate_openregister.py [termo_de_busca]
Exemplo: python scripts/validate_openregister.py "Siemens"
Custo aproximado: 1 crédito (autocomplete) + 10 créditos (detalhes) = 11 créditos.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

import os


def main() -> int:
    api_key = (os.getenv("OPENREGISTER_API_KEY") or "").strip()
    if not api_key:
        print("ERRO: OPENREGISTER_API_KEY não definida. Defina no .env para testar a API.")
        return 1

    query = (sys.argv[1] if len(sys.argv) > 1 else "Siemens").strip()
    if not query:
        query = "Siemens"

    from src import openregister_client

    print("=== 1. Autocomplete (GET /v1/autocomplete/company) ===")
    try:
        results = openregister_client.autocomplete_companies(query, api_key=api_key)
    except Exception as e:
        print(f"Falha no autocomplete: {e}")
        if hasattr(e, "status_code"):
            print(f"Status HTTP: {e.status_code}")
        if hasattr(e, "response") and hasattr(e.response, "status_code"):
            print(f"Status HTTP: {e.response.status_code}")
        return 1

    print(f"Query: {query!r} → {len(results)} resultado(s).")
    if not results:
        print("Nenhum resultado. Tente outro termo (ex.: python scripts/validate_openregister.py \"BMW AG\").")
        return 0

    first = results[0]
    company_id = (first.get("company_id") or "").strip()
    name = first.get("name") or "(sem nome)"
    print(f"Primeiro resultado: company_id={company_id!r}, name={name!r}")

    print("\n=== 2. Company details (GET /v1/company/{id}) + mapeamento para CompanyRaw ===")
    try:
        raw = openregister_client.get_company(company_id, api_key=api_key)
    except Exception as e:
        print(f"Falha ao obter detalhes: {e}")
        if hasattr(e, "status_code"):
            print(f"Status HTTP: {e.status_code}")
        if hasattr(e, "response") and hasattr(e.response, "status_code"):
            print(f"Status HTTP: {e.response.status_code}")
        return 1

    if raw is None:
        print("Resposta da API não pôde ser convertida para CompanyRaw (ex.: sem indicators).")
        return 1

    print("CompanyRaw: sim.")
    print(f"  company_id={raw.company_id!r}, name={raw.name!r}")
    print(f"  financials: {len(raw.financials)} ano(s).")
    if raw.financials:
        last = raw.financials[-1]
        print(f"  Último ano ({last.year}): Bilanzsumme={last.Bilanzsumme}, Eigenkapital={last.Eigenkapital}, net_income={last.net_income}")
    print("\nValidação concluída. A API e o mapeamento estão a funcionar.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

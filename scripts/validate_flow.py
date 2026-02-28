#!/usr/bin/env python3
"""
Valida carga de empresas + cálculo do Crisis Score sem LLM nem e-mail.
Uso: python scripts/validate_flow.py
Respeita .env: mock (default) ou OpenRegister (USE_OPENREGISTER_API=true + keys/IDs ou search queries).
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
    from src.data_loader import load_companies
    from src.calculator import compute_summary

    mock_path = ROOT / "mock_data.json"
    use_openregister = os.getenv("USE_OPENREGISTER_API", "").strip().lower() in ("1", "true", "yes")
    print("Carregando empresas..." + (" (OpenRegister)" if use_openregister else " (mock)"))
    try:
        companies = load_companies(ROOT, mock_path=mock_path)
    except Exception as e:
        print(f"Erro ao carregar: {e}")
        return 1

    print(f"  → {len(companies)} empresas carregadas.")

    print("Calculando Crisis Score por empresa (sem LLM)...")
    summaries = [compute_summary(c) for c in companies]
    print(f"  → {len(summaries)} resumos calculados.")

    print("\nResumo (primeiras 5):")
    for i, s in enumerate(summaries[:5], 1):
        print(f"  {i}. {s.name} — Score {s.crisis_score} ({s.crisis_category})")
    if len(summaries) > 5:
        print(f"  ... e mais {len(summaries) - 5}.")

    print("\nFluxo (carga + cálculo) validado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

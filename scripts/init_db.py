#!/usr/bin/env python3
"""
Initialize all PostgreSQL tables for Deal Catcher AI Agent.

Creates (idempotently):
  • users, sessions, reset_tokens   — auth layer (SQLAlchemy Core)
  • north_data_companies            — North Data ETL layer (SQLAlchemy ORM)

Run once before first deploy, and again whenever new models are added:
    python scripts/init_db.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

from src.auth_db import init_db as init_auth_db
from backend.database import Base, engine
import backend.models  # noqa: F401 — registers all ORM models with Base

print("Connecting to PostgreSQL...")
print(f"  URL: {__import__('os').environ.get('DATABASE_URL', '(not set)')}\n")

print("Creating auth tables (users, sessions, reset_tokens)...")
init_auth_db()
print("  → Done.\n")

print("Creating North Data tables (north_data_companies)...")
Base.metadata.create_all(bind=engine)
print("  → Done.\n")

print("All tables initialised successfully.")

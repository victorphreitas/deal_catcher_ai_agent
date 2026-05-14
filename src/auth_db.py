"""
Authentication Database — Deal Catcher AI Agent
PostgreSQL (via SQLAlchemy Core) · Table API, no ORM.
Tables: users · sessions · reset_tokens

Engine is a module-level singleton — safe to import from multiple threads.
The auth tables and the North Data ORM tables live in the same PostgreSQL
database but are managed independently (Core vs ORM, shared connection pool).
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import (
    Boolean,
    Column,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
)
from sqlalchemy.engine import Engine

# Self-contained load so auth_db works when imported standalone
# (scripts, tests) without relying on backend/config.py running first.
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

logger = logging.getLogger(__name__)

_DATABASE_URL: str = os.environ.get("DATABASE_URL", "")

if not _DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not configured.\n"
        "Add it to .env:\n"
        "  DATABASE_URL=postgresql://dealcatcher:changeme@localhost:5432/dealcatcher"
    )

metadata = MetaData()

# ── users ────────────────────────────────────────────────────────────────────
users_table = Table(
    "users",
    metadata,
    Column("id",            Integer,      primary_key=True, autoincrement=True),
    Column("email",         String(255),  unique=True, nullable=False, index=True),
    Column("password_hash", String(255),  nullable=False),
    Column("created_at",    Integer,      nullable=False),   # Unix timestamp
    Column("is_active",     Boolean,      default=True, nullable=False),
)

# ── sessions (long-lived — ~10 years) ────────────────────────────────────────
sessions_table = Table(
    "sessions",
    metadata,
    Column("id",         Integer,     primary_key=True, autoincrement=True),
    Column("token",      String(128), unique=True, nullable=False, index=True),
    Column("user_id",    Integer,     nullable=False, index=True),
    Column("email",      String(255), nullable=False),
    Column("created_at", Integer,     nullable=False),
    Column("expires_at", Integer,     nullable=False),
)

# ── reset_tokens (short-lived — 15 min) ─────────────────────────────────────
reset_tokens_table = Table(
    "reset_tokens",
    metadata,
    Column("id",         Integer,     primary_key=True, autoincrement=True),
    Column("token",      String(128), unique=True, nullable=False, index=True),
    Column("email",      String(255), nullable=False, index=True),
    Column("created_at", Integer,     nullable=False),
    Column("expires_at", Integer,     nullable=False),
    Column("used",       Boolean,     default=False, nullable=False),
)

# ── Engine singleton ─────────────────────────────────────────────────────────
_engine: Engine | None = None


def get_engine() -> Engine:
    """Return the shared PostgreSQL engine (created once per process)."""
    global _engine
    if _engine is None:
        _engine = create_engine(
            _DATABASE_URL,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
            echo=False,
        )
    return _engine


def init_db() -> Engine:
    """
    Create auth tables if they don't exist (idempotent via CREATE IF NOT EXISTS).
    Safe to call on every app start — SQLAlchemy checks table existence first.
    Returns the engine for use by AuthService.
    """
    engine = get_engine()
    metadata.create_all(engine)
    logger.info("Auth tables initialised (PostgreSQL @ %s).", _DATABASE_URL.split("@")[-1])
    return engine

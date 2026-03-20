"""
Authentication Database — Deal Catcher AI Agent
SQLite (via SQLAlchemy Core) · No heavy ORM, no external service required.
Tables: users · sessions · reset_tokens
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    text,
)
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# ── DB location: project root /data/auth.db ─────────────────────────────────
_DB_DIR = Path(__file__).resolve().parent.parent / "data"
_DB_DIR.mkdir(exist_ok=True)
DB_PATH = _DB_DIR / "auth.db"
DATABASE_URL = f"sqlite:///{DB_PATH}"

metadata = MetaData()

# ── users ────────────────────────────────────────────────────────────────────
users_table = Table(
    "users",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("email", String(255), unique=True, nullable=False, index=True),
    Column("password_hash", String(255), nullable=False),
    Column("created_at", Integer, nullable=False),        # Unix timestamp
    Column("is_active", Boolean, default=True, nullable=False),
)

# ── sessions (long-lived — ~10 years) ────────────────────────────────────────
sessions_table = Table(
    "sessions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("token", String(128), unique=True, nullable=False, index=True),
    Column("user_id", Integer, nullable=False, index=True),
    Column("email", String(255), nullable=False),
    Column("created_at", Integer, nullable=False),
    Column("expires_at", Integer, nullable=False),
)

# ── reset_tokens (short-lived — 15 min) ─────────────────────────────────────
reset_tokens_table = Table(
    "reset_tokens",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("token", String(128), unique=True, nullable=False, index=True),
    Column("email", String(255), nullable=False, index=True),
    Column("created_at", Integer, nullable=False),
    Column("expires_at", Integer, nullable=False),
    Column("used", Boolean, default=False, nullable=False),
)


def get_engine() -> Engine:
    """Return a thread-safe SQLite engine with WAL mode for concurrent Streamlit reads."""
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False},
        echo=False,
    )
    return engine


def init_db() -> Engine:
    """
    Create all tables if they don't exist.
    Safe to call on every app start.
    """
    engine = get_engine()
    metadata.create_all(engine)
    # Enable WAL journal mode for safer concurrent access
    with engine.connect() as conn:
        conn.execute(text("PRAGMA journal_mode=WAL"))
        conn.execute(text("PRAGMA foreign_keys=ON"))
    logger.info("Auth DB initialised at %s", DB_PATH)
    return engine

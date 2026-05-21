"""
Shared SQLAlchemy engine, session factory, and ORM declarative Base.

Public interface
----------------
engine       — the single SQLAlchemy Engine for this process.  Import and
               pass this to init_db() so auth tables share the same connection
               pool as the North Data ORM tables.
Base         — DeclarativeBase; all ORM models inherit from it.
SessionLocal — sessionmaker factory used by the get_db() FastAPI dependency.
get_db()     — FastAPI dependency that yields a transactional session.

Import order in backend/main.py guarantees backend/config.py's load_dotenv()
has already populated os.environ before this module is imported.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Generator

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# Belt-and-suspenders: load .env so this module is safe to import standalone
# (e.g. scripts/init_db.py) without relying on backend/config.py running first.
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

logger = logging.getLogger(__name__)

_DATABASE_URL: str = os.environ.get("DATABASE_URL", "")

if not _DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not configured.\n"
        "Add it to .env:\n"
        "  DATABASE_URL=postgresql://dealcatcher:changeme@localhost:5432/dealcatcher\n"
        "Then restart the server."
    )

engine = create_engine(
    _DATABASE_URL,
    pool_pre_ping=True,    # silently discard stale connections before use
    pool_size=5,
    max_overflow=10,
    echo=False,
)

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator:
    """FastAPI dependency — yields a transactional session, closes on exit."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

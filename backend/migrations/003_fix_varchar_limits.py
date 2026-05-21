"""
Migration 003 — Widen VARCHAR columns that are too narrow for real North Data exports.

Background
----------
The "Financials date" CSV column is exported by North Data as a full date string
(e.g. "31/12/2024" — 10 characters), but `financial_year_y0` was typed as
VARCHAR(8), causing a StringDataRightTruncation error on every ingestion that
contains a non-null date.

The same risk exists for `status`, `postal_code`, `last_financial_report_date`,
and `last_change_date` — their original limits were chosen for 4-digit year or
short-code values that don't match real CSV exports.

Widening VARCHAR in PostgreSQL is an instant metadata-only operation — no table
rewrite, no lock beyond ACCESS SHARE on the affected columns.

Columns changed
---------------
  financial_year_y0          VARCHAR(8)  → VARCHAR(50)   ← fixes the crash
  status                     VARCHAR(32) → VARCHAR(64)
  postal_code                VARCHAR(16) → VARCHAR(32)
  last_financial_report_date VARCHAR(32) → VARCHAR(50)
  last_change_date           VARCHAR(32) → VARCHAR(50)

Usage
-----
Standalone (no Alembic required):
    cd backend
    python migrations/003_fix_varchar_limits.py

Downgrade (restore original sizes — data loss if existing values exceed the old limit):
    python migrations/003_fix_varchar_limits.py downgrade

Alembic-compatible:
    The upgrade() / downgrade() functions follow the standard Alembic
    convention and can be adopted into an Alembic version file when needed.
"""
from __future__ import annotations

from sqlalchemy import text

_TABLE = "north_data_companies"

# (column_name, new_type, old_type)
_CHANGES: list[tuple[str, str, str]] = [
    ("financial_year_y0",          "VARCHAR(50)", "VARCHAR(8)"),
    ("status",                     "VARCHAR(64)", "VARCHAR(32)"),
    ("postal_code",                "VARCHAR(32)", "VARCHAR(16)"),
    ("last_financial_report_date", "VARCHAR(50)", "VARCHAR(32)"),
    ("last_change_date",           "VARCHAR(50)", "VARCHAR(32)"),
]

_UPGRADE_SQL = (
    f"ALTER TABLE {_TABLE}\n"
    + ",\n".join(
        f"  ALTER COLUMN {col} TYPE {new_type}"
        for col, new_type, _ in _CHANGES
    )
    + ";"
)

_DOWNGRADE_SQL = (
    f"ALTER TABLE {_TABLE}\n"
    + ",\n".join(
        f"  ALTER COLUMN {col} TYPE {old_type}"
        for col, _, old_type in _CHANGES
    )
    + ";"
)


# ── Alembic-compatible functions ──────────────────────────────────────────────

def upgrade(op=None) -> None:
    """Widen VARCHAR columns — instant in PostgreSQL (metadata-only)."""
    if op is not None:
        op.execute(text(_UPGRADE_SQL))
    else:
        _run_standalone(_UPGRADE_SQL)


def downgrade(op=None) -> None:
    """Restore original VARCHAR limits — will fail if existing values exceed the old size."""
    if op is not None:
        op.execute(text(_DOWNGRADE_SQL))
    else:
        _run_standalone(_DOWNGRADE_SQL)


# ── Standalone runner ─────────────────────────────────────────────────────────

def _run_standalone(sql: str) -> None:
    import os
    from pathlib import Path

    from dotenv import load_dotenv
    from sqlalchemy import create_engine

    # .env lives at the project root (two levels above backend/migrations/)
    load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env", override=False)
    db_url = os.environ.get("DATABASE_URL", "")
    if not db_url:
        raise RuntimeError("DATABASE_URL not set in .env")

    engine = create_engine(db_url)
    with engine.begin() as conn:
        print(f"Executing:\n{sql}\n")
        conn.execute(text(sql))
    print("Done.")


if __name__ == "__main__":
    import sys

    action = sys.argv[1] if len(sys.argv) > 1 else "upgrade"
    if action == "downgrade":
        print("Running DOWNGRADE (restoring original VARCHAR limits)…")
        downgrade()
    else:
        print("Running UPGRADE (widening VARCHAR columns)…")
        upgrade()

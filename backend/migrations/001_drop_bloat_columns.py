"""
Migration 001 — Drop Y1/Y2 and non-strategy columns from north_data_companies.

Background
----------
North Data's 49-column CSV export is a single-year snapshot.  The Y1/Y2
column groups were designed for a multi-year export format that is not used
and would never be populated.  Several other columns (ticker_symbol, isin,
register_type, state, address_supplement, address_raw, founded_date,
liquidation_date) are either absent from the 49-column CSV or outside the
scope of the distressed-Mittelstand M&A strategy.

Columns dropped (21 total)
--------------------------
Y1 group (6):  financial_year_y1, total_assets_eur_y1, revenue_eur_y1,
               earnings_eur_y1, taxes_eur_y1, employee_number_y1
Y2 group (6):  financial_year_y2, total_assets_eur_y2, revenue_eur_y2,
               earnings_eur_y2, taxes_eur_y2, employee_number_y2
Other (9):     ticker_symbol, isin, register_type, state,
               address_supplement, address_raw, founded_date,
               liquidation_date, (industry_code kept — used by NACE filter)

Usage
-----
Standalone (no Alembic required):
    cd backend
    python migrations/001_drop_bloat_columns.py

Alembic-compatible:
    The upgrade() / downgrade() functions below follow the standard Alembic
    convention and can be wrapped in an Alembic version file once Alembic is
    added to requirements.txt.
"""
from __future__ import annotations

from sqlalchemy import text

# ── SQL statements ────────────────────────────────────────────────────────────

_TABLE = "north_data_companies"

_DROP_COLS = [
    # Y1 group
    "financial_year_y1",
    "total_assets_eur_y1",
    "revenue_eur_y1",
    "earnings_eur_y1",
    "taxes_eur_y1",
    "employee_number_y1",
    # Y2 group
    "financial_year_y2",
    "total_assets_eur_y2",
    "revenue_eur_y2",
    "earnings_eur_y2",
    "taxes_eur_y2",
    "employee_number_y2",
    # Non-strategy / absent from 49-col CSV
    "ticker_symbol",
    "isin",
    "register_type",
    "state",
    "address_supplement",
    "address_raw",
    "founded_date",
    "liquidation_date",
]

# PostgreSQL supports multi-column DROP in one ALTER TABLE statement.
_UPGRADE_SQL = (
    f"ALTER TABLE {_TABLE}\n"
    + ",\n".join(f"  DROP COLUMN IF EXISTS {col}" for col in _DROP_COLS)
    + ";"
)

# Downgrade re-creates the columns as nullable so existing data is unaffected.
# Column types match the original ORM definitions.
_DOWNGRADE_COLS: list[tuple[str, str]] = [
    ("financial_year_y1",   "VARCHAR(8)"),
    ("total_assets_eur_y1", "NUMERIC(20,2)"),
    ("revenue_eur_y1",      "NUMERIC(20,2)"),
    ("earnings_eur_y1",     "NUMERIC(20,2)"),
    ("taxes_eur_y1",        "NUMERIC(20,2)"),
    ("employee_number_y1",  "INTEGER"),
    ("financial_year_y2",   "VARCHAR(8)"),
    ("total_assets_eur_y2", "NUMERIC(20,2)"),
    ("revenue_eur_y2",      "NUMERIC(20,2)"),
    ("earnings_eur_y2",     "NUMERIC(20,2)"),
    ("taxes_eur_y2",        "NUMERIC(20,2)"),
    ("employee_number_y2",  "INTEGER"),
    ("ticker_symbol",       "VARCHAR(32)"),
    ("isin",                "VARCHAR(16)"),
    ("register_type",       "VARCHAR(16)"),
    ("state",               "VARCHAR(128)"),
    ("address_supplement",  "VARCHAR(255)"),
    ("address_raw",         "VARCHAR(512)"),
    ("founded_date",        "VARCHAR(32)"),
    ("liquidation_date",    "VARCHAR(32)"),
]

_DOWNGRADE_SQL = (
    f"ALTER TABLE {_TABLE}\n"
    + ",\n".join(f"  ADD COLUMN IF NOT EXISTS {col} {dtype}" for col, dtype in _DOWNGRADE_COLS)
    + ";"
)


# ── Alembic-compatible functions ──────────────────────────────────────────────

def upgrade(op=None) -> None:
    """Drop all bloat columns — safe to run repeatedly (IF EXISTS guards)."""
    if op is not None:
        op.execute(text(_UPGRADE_SQL))
    else:
        _run_standalone(_UPGRADE_SQL)


def downgrade(op=None) -> None:
    """Re-add columns as NULL — data loss is irreversible."""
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

    load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)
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
        print("Running DOWNGRADE (re-adding columns)…")
        downgrade()
    else:
        print("Running UPGRADE (dropping bloat columns)…")
        upgrade()

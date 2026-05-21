"""
Migration 002 — Add P0/P1 M&A distress-core columns to north_data_companies.

Background
----------
The 49-column North Data CSV export contains seven financial metrics that are
critical to the three-pillar M&A distress strategy but were not previously
ingested:

  Pillar 1 — Cash Bleeding:
    earnings_cagr_pct   ("Earnings CAGR %")   — North Data pre-computed multi-year trend
    revenue_cagr_pct    ("Revenue CAGR %")    — North Data pre-computed multi-year trend

  Pillar 2 — Insolvency Risk:
    equity_eur          ("Equity EUR")        — negative equity = §19 InsO territory
    liabilities_eur     ("Liabilities EUR")   — needed for D/E ratio

  Pillar 3 — Liquidation Value:
    real_estate_eur     ("Real estate EUR")   — highest-recovery hard asset
    pension_provisions_eur ("Pension provisions EUR") — hidden liability reducing net recovery

  Liquidity proxy:
    cash_on_hand_eur    ("Cash on hand EUR")  — leading insolvency indicator

A B-tree index on equity_eur is also added — the most selective filter in the
strategy (negative equity = legal insolvency obligation).

Usage
-----
Standalone (no Alembic required):
    cd backend
    python migrations/002_add_distress_core_columns.py

Downgrade (remove the added columns):
    python migrations/002_add_distress_core_columns.py downgrade

Alembic-compatible:
    The upgrade() / downgrade() functions follow the standard Alembic
    convention and can be adopted into an Alembic version file when needed.
"""
from __future__ import annotations

from sqlalchemy import text

# ── SQL statements ────────────────────────────────────────────────────────────

_TABLE = "north_data_companies"

_ADD_COLS: list[tuple[str, str]] = [
    # Pillar 2 — Insolvency Risk
    ("equity_eur",             "NUMERIC(20,2)"),   # can be negative
    ("liabilities_eur",        "NUMERIC(20,2)"),
    # Pillar 3 — Liquidation Value
    ("real_estate_eur",        "NUMERIC(20,2)"),
    ("pension_provisions_eur", "NUMERIC(20,2)"),   # hidden liability
    # Liquidity
    ("cash_on_hand_eur",       "NUMERIC(20,2)"),
    # Pillar 1 — Cash Bleeding (CAGR %, stored as plain number e.g. -15.30)
    ("earnings_cagr_pct",      "NUMERIC(8,2)"),
    ("revenue_cagr_pct",       "NUMERIC(8,2)"),
]

_UPGRADE_SQL = (
    f"ALTER TABLE {_TABLE}\n"
    + ",\n".join(
        f"  ADD COLUMN IF NOT EXISTS {col} {dtype}"
        for col, dtype in _ADD_COLS
    )
    + ";"
)

# Index on equity_eur — most selective distress filter; negative equity = §19 InsO
_UPGRADE_INDEX = (
    f"CREATE INDEX IF NOT EXISTS ix_north_data_equity "
    f"ON {_TABLE} (equity_eur);"
)

_DOWNGRADE_INDEX = "DROP INDEX IF EXISTS ix_north_data_equity;"

_DOWNGRADE_SQL = (
    f"ALTER TABLE {_TABLE}\n"
    + ",\n".join(
        f"  DROP COLUMN IF EXISTS {col}"
        for col, _ in _ADD_COLS
    )
    + ";"
)


# ── Alembic-compatible functions ──────────────────────────────────────────────

def upgrade(op=None) -> None:
    """Add distress-core columns and equity index — idempotent (IF NOT EXISTS)."""
    if op is not None:
        op.execute(text(_UPGRADE_SQL))
        op.execute(text(_UPGRADE_INDEX))
    else:
        _run_standalone([_UPGRADE_SQL, _UPGRADE_INDEX])


def downgrade(op=None) -> None:
    """Drop the equity index then the columns — data loss is irreversible."""
    if op is not None:
        op.execute(text(_DOWNGRADE_INDEX))
        op.execute(text(_DOWNGRADE_SQL))
    else:
        _run_standalone([_DOWNGRADE_INDEX, _DOWNGRADE_SQL])


# ── Standalone runner ─────────────────────────────────────────────────────────

def _run_standalone(statements: list[str]) -> None:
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
        for sql in statements:
            print(f"Executing:\n{sql}\n")
            conn.execute(text(sql))
    print("Done.")


if __name__ == "__main__":
    import sys

    action = sys.argv[1] if len(sys.argv) > 1 else "upgrade"
    if action == "downgrade":
        print("Running DOWNGRADE (removing distress-core columns)…")
        downgrade()
    else:
        print("Running UPGRADE (adding distress-core columns)…")
        upgrade()

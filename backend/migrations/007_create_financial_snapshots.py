"""
Migration 007 — Create nd_financial_snapshots (YoY time-series log).

Background
----------
The existing north_data_companies table uses an UPSERT that overwrites
financial data on every CSV re-ingest — it is a current-snapshot store only.
This migration introduces a parallel accumulator table that appends one row
per company per financial year, enabling Year-over-Year M&A trend analysis
(equity deterioration curves, multi-year §19 InsO screening, earnings CAGR
trajectories) without touching the existing search pipeline.

Design decisions
----------------
  No FK to north_data_companies
      Decoupled by design: if North Data corrects a company name, the snapshot
      history remains queryable by its immutable registry coordinates.

  Unique key: (register_id, register_court, financial_year)
      Named uq_nd_snapshot_company_year.  NULLS NOT DISTINCT (PG 15+) mirrors
      the semantics of uq_north_data_register in the parent table.

  financial_year stored as VARCHAR(50)
      Preserves the raw "Financials date" string from North Data's CSV export
      (e.g. "31/12/2024").  Use _parse_report_date() for date comparisons.

  ingested_at is immutable
      The ON CONFLICT DO UPDATE in the ETL deliberately excludes ingested_at
      so the first-seen timestamp survives repeated re-ingests of the same year.

  crisis_score / crisis_category start NULL
      Populated by a future post-ingestion scoring pass — not computed at ETL time.

ETL integration
---------------
  ETL step 6 in backend/services/etl_service.py writes to this table
  immediately after step 5 commits to north_data_companies.  Step 6 failures
  are non-fatal — the primary upsert is already durable.

Usage
-----
Standalone (no Alembic required):
    cd backend
    python migrations/007_create_financial_snapshots.py

Downgrade (DROP the table — irreversible data loss):
    python migrations/007_create_financial_snapshots.py downgrade

Alembic-compatible:
    The upgrade() / downgrade() functions follow the standard Alembic convention
    and can be adopted into an Alembic version file when Alembic is introduced.
"""
from __future__ import annotations

from sqlalchemy import text

_TABLE = "nd_financial_snapshots"

# ── Upgrade — create table + indexes ─────────────────────────────────────────

_UPGRADE_SQL = f"""
CREATE TABLE IF NOT EXISTS {_TABLE} (
    id                     SERIAL          PRIMARY KEY,

    -- Company anchor (business key; no FK — decoupled from north_data_companies)
    register_id            VARCHAR(128),
    register_court         VARCHAR(255),
    northdata_id           VARCHAR(64),
    company_name           VARCHAR(512)    NOT NULL,

    -- Temporal anchor
    -- financial_year stores the raw "Financials date" string from North Data
    -- (e.g. "31/12/2024"). VARCHAR preserves the original precision.
    financial_year         VARCHAR(50)     NOT NULL,
    source_file            VARCHAR(255),
    ingested_at            TIMESTAMP       NOT NULL DEFAULT NOW(),

    -- F: Financials (no _y0 suffix — each row IS a specific year)
    total_assets_eur       NUMERIC(20, 2),
    revenue_eur            NUMERIC(20, 2),
    earnings_eur           NUMERIC(20, 2),
    taxes_eur              NUMERIC(20, 2),
    employee_number        INTEGER,

    -- G: M&A Distress Core
    equity_eur             NUMERIC(20, 2),   -- negative = §19 InsO territory
    liabilities_eur        NUMERIC(20, 2),
    cash_on_hand_eur       NUMERIC(20, 2),
    pension_provisions_eur NUMERIC(20, 2),
    real_estate_eur        NUMERIC(20, 2),
    earnings_cagr_pct      NUMERIC(8,  2),
    revenue_cagr_pct       NUMERIC(8,  2),

    -- Pipeline output (populated by post-ingestion scoring; NULL at ingest time)
    crisis_score           NUMERIC(5,  2),
    crisis_category        VARCHAR(32),

    -- One snapshot per company per financial year.
    -- NULLS NOT DISTINCT: (NULL, NULL, year) is treated as one entity,
    -- matching uq_north_data_register semantics.  Requires PostgreSQL 15+.
    CONSTRAINT uq_nd_snapshot_company_year
        UNIQUE NULLS NOT DISTINCT (register_id, register_court, financial_year)
);
"""

_UPGRADE_INDEXES = [
    f"CREATE INDEX IF NOT EXISTS ix_nd_snap_register"
    f"  ON {_TABLE} (register_id, register_court);",

    f"CREATE INDEX IF NOT EXISTS ix_nd_snap_year"
    f"  ON {_TABLE} (financial_year);",

    f"CREATE INDEX IF NOT EXISTS ix_nd_snap_equity"
    f"  ON {_TABLE} (equity_eur);",

    f"CREATE INDEX IF NOT EXISTS ix_nd_snap_score"
    f"  ON {_TABLE} (crisis_score);",
]

# ── Downgrade — drop table (all indexes are dropped automatically) ────────────

_DOWNGRADE_SQL = f"DROP TABLE IF EXISTS {_TABLE};"


# ── Alembic-compatible functions ──────────────────────────────────────────────

def upgrade(op=None) -> None:
    """Create nd_financial_snapshots and its indexes — idempotent (IF NOT EXISTS)."""
    if op is not None:
        op.execute(text(_UPGRADE_SQL))
        for idx_sql in _UPGRADE_INDEXES:
            op.execute(text(idx_sql))
    else:
        _run_standalone([_UPGRADE_SQL] + _UPGRADE_INDEXES)


def downgrade(op=None) -> None:
    """Drop nd_financial_snapshots — CASCADE removes all indexes. Irreversible."""
    if op is not None:
        op.execute(text(_DOWNGRADE_SQL))
    else:
        _run_standalone([_DOWNGRADE_SQL])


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
            print(f"Executing:\n{sql.strip()}\n")
            conn.execute(text(sql))
    print("Done.")


if __name__ == "__main__":
    import sys

    action = sys.argv[1] if len(sys.argv) > 1 else "upgrade"
    if action == "downgrade":
        print("Running DOWNGRADE (dropping nd_financial_snapshots — data loss)…")
        downgrade()
    else:
        print("Running UPGRADE (creating nd_financial_snapshots)…")
        upgrade()

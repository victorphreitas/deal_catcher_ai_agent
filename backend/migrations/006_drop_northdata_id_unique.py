"""
Migration 006 — Drop the unique constraint on northdata_id in north_data_companies.

Background
----------
northdata_id is a third-party identifier assigned by North Data's platform.
Treating it as a strict unique constraint is dangerous because:

  1. Silent batch failures — if two CSV rows collide on northdata_id while
     having different register_id / register_court combinations (i.e. different
     row_hash values), PostgreSQL raises an unhandled unique violation that rolls
     back the entire 500-row batch containing the offending row.  The API returns
     HTTP 422 "Database write failed" with no row-level detail.

  2. External ID instability — North Data may reassign or correct northdata_id
     values across export generations.  External IDs should never be the single
     source of identity in our schema.

  3. True identity is already enforced — row_hash (SHA-256 of
     "{register_id}::{register_court}") and uq_north_data_register are the
     canonical dedup keys.  northdata_id is a supplementary lookup attribute.

What changes
------------
  DROPPED:  north_data_companies_northdata_id_key  (UNIQUE constraint + its index)
            — this is the implicit name PostgreSQL assigns when SQLAlchemy
              Column(..., unique=True) is used without an explicit constraint name.

  KEPT:     ix_north_data_companies_northdata_id   (plain B-tree index)
            — created by index=True on the same column; serves all point-lookups
              by northdata_id without enforcing uniqueness.

  ORM:      northdata_id = Column(String(64), nullable=True, index=True)
            — unique=True removed in backend/models/north_data.py simultaneously.

Usage
-----
Standalone (no Alembic required):
    cd backend
    python migrations/006_drop_northdata_id_unique.py

Downgrade (restore the constraint — only safe if the column is already unique):
    python migrations/006_drop_northdata_id_unique.py downgrade

Alembic-compatible:
    The upgrade() / downgrade() functions follow the standard Alembic convention
    and can be adopted into an Alembic version file when Alembic is introduced.
"""
from __future__ import annotations

from sqlalchemy import text

_TABLE      = "north_data_companies"
_CONSTRAINT = "north_data_companies_northdata_id_key"

# DROP the unique constraint.  The plain non-unique index
# ix_north_data_companies_northdata_id (created by index=True) is a separate
# object and is unaffected by this statement.
_UPGRADE_SQL = (
    f"ALTER TABLE {_TABLE}\n"
    f"  DROP CONSTRAINT IF EXISTS {_CONSTRAINT};"
)

# Restore the unique constraint.  Only run downgrade when you are certain
# the column contains no duplicate values — otherwise PostgreSQL will reject
# the ADD CONSTRAINT statement.
_DOWNGRADE_SQL = (
    f"ALTER TABLE {_TABLE}\n"
    f"  ADD CONSTRAINT {_CONSTRAINT} UNIQUE (northdata_id);"
)


# ── Alembic-compatible functions ──────────────────────────────────────────────

def upgrade(op=None) -> None:
    """Drop the northdata_id unique constraint — idempotent (IF EXISTS guard)."""
    if op is not None:
        op.execute(text(_UPGRADE_SQL))
    else:
        _run_standalone([_UPGRADE_SQL])


def downgrade(op=None) -> None:
    """Restore the northdata_id unique constraint — only safe on clean data."""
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
            print(f"Executing:\n{sql}\n")
            conn.execute(text(sql))
    print("Done.")


if __name__ == "__main__":
    import sys

    action = sys.argv[1] if len(sys.argv) > 1 else "upgrade"
    if action == "downgrade":
        print("Running DOWNGRADE (restoring northdata_id unique constraint)…")
        downgrade()
    else:
        print("Running UPGRADE (dropping northdata_id unique constraint)…")
        upgrade()

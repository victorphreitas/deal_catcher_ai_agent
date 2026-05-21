"""
Migration 004 — Add is_admin column to users table and flag the admin account.

Background
----------
Admin status was previously determined at runtime by comparing user.email
against the ADMIN_EMAIL environment variable.  This migration moves admin
identity into the database so that:

  • require_admin() reads user.is_admin from the DB — no env-var comparison
  • The admin designation survives email-provider changes
  • Future admin management (grant/revoke) can be done via SQL or a UI action

Changes
-------
  ALTER TABLE users ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT FALSE;
  UPDATE users SET is_admin = TRUE WHERE email = 'victorphreitas@gmail.com';

Deployment order
----------------
  1. Run this migration BEFORE deploying the new application code.
     The new code reads user.is_admin; if the column doesn't exist the app
     will fail on the first authenticated request.
  2. Deploy application code (src/auth_service.py, backend/dependencies.py, etc.)

Usage
-----
Standalone (recommended):
    cd <project-root>
    python backend/migrations/004_add_is_admin_to_users.py

Downgrade (removes the column — admin check reverts to env-var comparison):
    python backend/migrations/004_add_is_admin_to_users.py downgrade

Alembic-compatible:
    The upgrade() / downgrade() functions follow the standard Alembic
    convention and can be wrapped in an Alembic version file when needed.
"""
from __future__ import annotations

from sqlalchemy import text

# ── Admin email to promote — change this before running if your admin differs ─
_ADMIN_EMAIL = "victorphreitas@gmail.com"

# ── SQL statements ────────────────────────────────────────────────────────────

_ADD_COLUMN_SQL = """\
ALTER TABLE users
  ADD COLUMN IF NOT EXISTS is_admin BOOLEAN NOT NULL DEFAULT FALSE;"""

_SET_ADMIN_SQL = f"""\
UPDATE users
  SET is_admin = TRUE
  WHERE email = '{_ADMIN_EMAIL}';"""

_DROP_COLUMN_SQL = """\
ALTER TABLE users
  DROP COLUMN IF EXISTS is_admin;"""


# ── Alembic-compatible functions ──────────────────────────────────────────────

def upgrade(op=None) -> None:
    """Add is_admin column and flag the admin account — idempotent (IF NOT EXISTS)."""
    if op is not None:
        op.execute(text(_ADD_COLUMN_SQL))
        op.execute(text(_SET_ADMIN_SQL))
    else:
        _run_standalone([_ADD_COLUMN_SQL, _SET_ADMIN_SQL])


def downgrade(op=None) -> None:
    """Drop the is_admin column — admin check reverts to env-var email comparison."""
    if op is not None:
        op.execute(text(_DROP_COLUMN_SQL))
    else:
        _run_standalone([_DROP_COLUMN_SQL])


# ── Standalone runner ─────────────────────────────────────────────────────────

def _run_standalone(statements: list[str]) -> None:
    import os
    from pathlib import Path

    from dotenv import load_dotenv
    from sqlalchemy import create_engine

    load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env", override=False)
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
        print("Running DOWNGRADE (dropping is_admin column)…")
        downgrade()
    else:
        print(f"Running UPGRADE (adding is_admin, flagging {_ADMIN_EMAIL})…")
        upgrade()

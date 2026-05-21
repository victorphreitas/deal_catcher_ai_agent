"""
Migration 005 — Create whitelisted_emails table and import data/whitelist.json.

upgrade():
  1. CREATE TABLE whitelisted_emails (id, email UNIQUE, added_at, added_by)
  2. Import emails from data/whitelist.json (if it exists) with added_by='migration'

downgrade():
  DROP TABLE whitelisted_emails

After running upgrade() successfully, data/whitelist.json can be deleted.
The file is NOT removed by this script — see decommission instructions in the
Phase 4 audit notes.

Run standalone:
    python -m backend.migrations.005_create_whitelisted_emails
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from sqlalchemy import text

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS whitelisted_emails (
    id       SERIAL PRIMARY KEY,
    email    VARCHAR(255) NOT NULL UNIQUE,
    added_at INTEGER      NOT NULL,
    added_by VARCHAR(255)
);
CREATE INDEX IF NOT EXISTS ix_whitelisted_emails_email ON whitelisted_emails (email);
"""

_DROP_TABLE_SQL = "DROP TABLE IF EXISTS whitelisted_emails;"


def upgrade(op=None) -> None:
    """Create the table and import existing whitelist.json data."""
    if op is not None:
        engine = op.get_bind()
    else:
        engine = _get_engine()

    with engine.begin() as conn:
        for stmt in _CREATE_TABLE_SQL.strip().split(";"):
            stmt = stmt.strip()
            if stmt:
                conn.execute(text(stmt))
        logger.info("whitelisted_emails table created (or already existed).")

    # Import data/whitelist.json if it exists
    whitelist_path = _PROJECT_ROOT / "data" / "whitelist.json"
    if not whitelist_path.exists():
        logger.info("data/whitelist.json not found — no emails imported.")
        return

    try:
        data = json.loads(whitelist_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Could not read whitelist.json: %s", exc)
        return

    if not isinstance(data, list):
        logger.warning("whitelist.json has unexpected format — skipping import.")
        return

    emails = sorted({e.lower().strip() for e in data if isinstance(e, str) and e.strip()})
    now = int(time.time())
    imported = 0

    with engine.begin() as conn:
        for email in emails:
            conn.execute(
                text(
                    "INSERT INTO whitelisted_emails (email, added_at, added_by) "
                    "VALUES (:email, :added_at, :added_by) "
                    "ON CONFLICT (email) DO NOTHING"
                ),
                {"email": email, "added_at": now, "added_by": "migration"},
            )
            imported += 1

    logger.info("Imported %d email(s) from whitelist.json into whitelisted_emails.", imported)


def downgrade(op=None) -> None:
    """Drop the whitelisted_emails table."""
    if op is not None:
        engine = op.get_bind()
    else:
        engine = _get_engine()

    with engine.begin() as conn:
        conn.execute(text(_DROP_TABLE_SQL))
    logger.info("whitelisted_emails table dropped.")


def _get_engine():
    from pathlib import Path as _Path
    from dotenv import load_dotenv
    import os

    load_dotenv(_PROJECT_ROOT / ".env", override=False)
    db_url = os.environ.get("DATABASE_URL", "")
    if not db_url:
        raise RuntimeError("DATABASE_URL is not configured in .env")

    from sqlalchemy import create_engine
    return create_engine(db_url, pool_pre_ping=True)


def _run_standalone() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logger.info("Running migration 005 upgrade …")
    upgrade()
    logger.info("Migration 005 complete.")


if __name__ == "__main__":
    _run_standalone()

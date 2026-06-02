"""
Utility script — wipe North Data tables before a clean re-ingest.

Truncates nd_financial_snapshots and north_data_companies (in that order)
and resets their auto-increment sequences.  No other tables are touched.

Usage (from project root):
    python -m backend.services.wipe_north_db
"""
from sqlalchemy import text

from backend.database import engine


def wipe_north_data_tables() -> None:
    with engine.begin() as conn:
        # Snapshots first — no FK exists, but it mirrors ingest order in reverse.
        conn.execute(text("TRUNCATE TABLE nd_financial_snapshots RESTART IDENTITY CASCADE;"))
        conn.execute(text("TRUNCATE TABLE north_data_companies   RESTART IDENTITY CASCADE;"))
    # engine.begin() auto-commits on clean exit, auto-rolls back on exception.


if __name__ == "__main__":
    print("Wiping North Data tables...")
    wipe_north_data_tables()
    print("Done — nd_financial_snapshots and north_data_companies are empty and sequences reset.")
    print("You can now upload the new German CSV.")

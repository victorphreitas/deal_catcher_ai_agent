"""
One-shot migration: creates the German Full-Text Search GIN index on
north_data_companies.subject.

CREATE INDEX CONCURRENTLY must run outside a transaction block — this script
opens the connection with AUTOCOMMIT to satisfy that PostgreSQL requirement.

Run from the project root:
    python -m backend.services.create_fts_index_temp
"""
from sqlalchemy import text

from backend.database import engine

_SQL = text("""
    CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_north_data_subject_fts
        ON north_data_companies
        USING gin(to_tsvector('german', coalesce(subject, '')));
""")

if __name__ == "__main__":
    print("Creating German FTS GIN index on north_data_companies.subject …")
    with engine.execution_options(isolation_level="AUTOCOMMIT").connect() as conn:
        conn.execute(_SQL)
    print("German Full-Text Search index created successfully!")
    print("Index: ix_north_data_subject_fts (gin / to_tsvector('german', ...))")

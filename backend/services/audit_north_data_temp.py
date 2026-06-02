"""
Read-only data profiling audit for north_data_companies.
Diagnoses why FTS on 'transport' returns 0 results despite ILIKE matches.

Run from project root:
    python -m backend.services.audit_north_data_temp
"""
from sqlalchemy import text
from backend.database import engine

_SEP = "-" * 60

def run(conn, sql, **params):
    return conn.execute(text(sql), params)

if __name__ == "__main__":
    with engine.execution_options(isolation_level="AUTOCOMMIT").connect() as conn:

        # 1. Total rows
        total = run(conn, "SELECT COUNT(*) FROM north_data_companies").scalar()
        print(_SEP)
        print(f"[1] TOTAL ROWS: {total:,}")

        # 2. ILIKE check
        ilike_count = run(conn, """
            SELECT COUNT(*) FROM north_data_companies
            WHERE subject ILIKE '%transport%'
        """).scalar()
        print(_SEP)
        print(f"[2] ILIKE '%transport%' matches: {ilike_count:,}")

        # 3. FTS check
        fts_count = run(conn, """
            SELECT COUNT(*) FROM north_data_companies
            WHERE to_tsvector('german', coalesce(subject, ''))
                  @@ plainto_tsquery('german', 'transport')
        """).scalar()
        print(_SEP)
        print(f"[3] FTS plainto_tsquery('german','transport') matches: {fts_count:,}")

        # 4. Rows where ILIKE matches but FTS does NOT
        mismatch_rows = run(conn, """
            SELECT name, subject
            FROM north_data_companies
            WHERE subject ILIKE '%transport%'
              AND NOT (
                  to_tsvector('german', coalesce(subject, ''))
                  @@ plainto_tsquery('german', 'transport')
              )
            LIMIT 3
        """).fetchall()
        print(_SEP)
        print(f"[4] ILIKE=TRUE but FTS=FALSE samples (up to 3):")
        if mismatch_rows:
            for i, row in enumerate(mismatch_rows, 1):
                print(f"  [{i}] name   : {row[0]}")
                print(f"       subject: {row[1]}")
        else:
            print("  (none — ILIKE and FTS agree on all rows)")

        # 4b. Bonus: show the raw tsvector for one ILIKE-matching row to inspect stemming
        sample_subject = run(conn, """
            SELECT subject,
                   to_tsvector('german', coalesce(subject, '')) AS tsv
            FROM north_data_companies
            WHERE subject ILIKE '%transport%'
            LIMIT 1
        """).fetchone()
        if sample_subject:
            print(_SEP)
            print("[4b] Sample tsvector for one ILIKE-matching row:")
            print(f"     subject : {sample_subject[0]}")
            print(f"     tsvector: {sample_subject[1]}")

        # 5. Top 5 industry segments
        top_industries = run(conn, """
            SELECT industry_segment, COUNT(*) AS cnt
            FROM north_data_companies
            WHERE industry_segment IS NOT NULL
            GROUP BY industry_segment
            ORDER BY cnt DESC
            LIMIT 5
        """).fetchall()
        print(_SEP)
        print("[5] TOP 5 INDUSTRY SEGMENTS:")
        for rank, row in enumerate(top_industries, 1):
            print(f"  {rank}. {row[0]}  ({row[1]:,} companies)")

        # Bonus: null subject stats
        null_subjects = run(conn, """
            SELECT COUNT(*) FROM north_data_companies WHERE subject IS NULL
        """).scalar()
        empty_subjects = run(conn, """
            SELECT COUNT(*) FROM north_data_companies WHERE subject = ''
        """).scalar()
        print(_SEP)
        print(f"[6] NULL subject rows : {null_subjects:,}")
        print(f"    EMPTY subject rows : {empty_subjects:,}")
        populated = total - null_subjects - empty_subjects if total else 0
        print(f"    POPULATED subject  : {populated:,}")
        print(_SEP)

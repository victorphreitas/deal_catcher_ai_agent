"""
End-to-end simulation of a North Data keyword search.

Replicates the exact filter-building logic from run_north_data_search() and
prints the compiled SQL WHERE clause plus execution counts so the "silent
killer" causing 0 UI results can be identified.

Run from project root:
    python -m backend.services.audit_sql_trace_temp
"""
import logging
import traceback

from sqlalchemy import func, or_, select, text

from backend.database import SessionLocal, engine
from backend.models.north_data import NorthDataCompany
from backend.services.north_data_search import _STATUS_QUERY_MAP, _normalize

# ── Enable SQLAlchemy SQL logging so the exact compiled query is printed ───────
logging.basicConfig(level=logging.WARNING)
logging.getLogger("sqlalchemy.engine").setLevel(logging.INFO)

_SEP = "=" * 70

# ── Mock payload — exactly what the frontend sends for this search ─────────────
MOCK_FILTERS = {
    "data_source":        "north_data",
    "nd_keyword_subject": "transport",
    "nd_company_status":  "active",
}

PAGE_SIZE = 50

if __name__ == "__main__":
    print(_SEP)
    print("MOCK FILTERS:", MOCK_FILTERS)
    print(_SEP)

    db = SessionLocal()
    try:
        # ── Step 1: replicate the filter-building block verbatim ───────────────
        q = select(NorthDataCompany).where(NorthDataCompany.name.isnot(None))

        if MOCK_FILTERS.get("nd_keyword_subject"):
            tokens = [t.strip() for t in MOCK_FILTERS["nd_keyword_subject"].split(",") if t.strip()]
            print(f"[keyword] tokens parsed: {tokens}")
            if tokens:
                q = q.where(or_(*(
                    cond
                    for token in tokens
                    for cond in (
                        NorthDataCompany.name.ilike(f"%{token}%"),
                        NorthDataCompany.industry_segment.ilike(f"%{token}%"),
                        func.to_tsvector('german', func.coalesce(NorthDataCompany.subject, '')).op('@@')(
                            func.plainto_tsquery('german', token)
                        ),
                    )
                )))

        if MOCK_FILTERS.get("nd_company_status"):
            raw_status = MOCK_FILTERS["nd_company_status"]
            db_status = _STATUS_QUERY_MAP.get(raw_status.lower(), raw_status)
            print(f"[status]  raw='{raw_status}'  →  db_status='{db_status}'")
            q = q.where(NorthDataCompany.status.ilike(f"%{db_status}%"))

        # ── Step 2: print the compiled SQL WHERE clause ────────────────────────
        print(_SEP)
        print("COMPILED SQL (SQLAlchemy literal_binds):")
        try:
            from sqlalchemy.dialects import postgresql
            compiled = q.compile(
                dialect=postgresql.dialect(),
                compile_kwargs={"literal_binds": True},
            )
            full_sql = str(compiled)
            # Extract and print just the WHERE section for readability
            where_start = full_sql.upper().find("WHERE")
            if where_start != -1:
                print(full_sql[where_start:])
            else:
                print(full_sql)
        except Exception as compile_err:
            print(f"  (compile error: {compile_err} — see sqlalchemy.engine log above)")
        print(_SEP)

        # ── Step 3: COUNT query ────────────────────────────────────────────────
        count_q = select(func.count()).select_from(q.subquery())
        total_matches = db.execute(count_q).scalar_one()
        print(f"TOTAL MATCHES (COUNT query): {total_matches}")

        # ── Step 4: fetch first page ───────────────────────────────────────────
        q = q.order_by(
            NorthDataCompany.equity_eur.asc().nullslast(),
            NorthDataCompany.crisis_score.desc().nullslast(),
            NorthDataCompany.earnings_eur_y0.asc().nullslast(),
        ).limit(PAGE_SIZE)

        rows = db.execute(q).scalars().all()
        print(f"ROWS RETURNED (first page): {len(rows)}")
        print(_SEP)

        # ── Step 5: test _normalize on every returned row ─────────────────────
        print("NORMALIZATION TEST:")
        norm_ok = 0
        norm_fail = 0
        for row in rows:
            try:
                _normalize(row, 1, "narrative")
                norm_ok += 1
            except Exception as norm_err:
                norm_fail += 1
                print(f"  ✗ row id={row.id} name={row.name!r}")
                print(f"    error: {norm_err}")
                traceback.print_exc()
                if norm_fail >= 3:
                    print("  (stopping after 3 normalization errors)")
                    break

        print(f"  Normalization: {norm_ok} OK  /  {norm_fail} FAILED  (out of {len(rows)} rows)")
        print(_SEP)

        # ── Step 6: sanity-check plain ILIKE with no status filter ────────────
        plain_ilike_count = db.execute(
            text("SELECT COUNT(*) FROM north_data_companies WHERE subject ILIKE '%transport%'")
        ).scalar()
        print(f"SANITY — plain ILIKE '%transport%' on subject (no status): {plain_ilike_count}")

        # ── Step 7: status filter alone ────────────────────────────────────────
        status_only = db.execute(
            text("SELECT COUNT(*) FROM north_data_companies WHERE status ILIKE '%aktiv%'")
        ).scalar()
        print(f"SANITY — status ILIKE '%aktiv%' alone: {status_only}")
        print(_SEP)

    except Exception as exc:
        print("FATAL ERROR during trace:")
        traceback.print_exc()
    finally:
        db.close()

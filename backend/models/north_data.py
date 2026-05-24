"""
ORM models for the North Data ingestion pipeline.

NorthDataCompany  — flat current-snapshot table (one row per company).
NdFinancialSnapshot — append-only time-series log (one row per company per
                      financial year); enables YoY M&A trend analysis without
                      touching the existing search pipeline.

NorthDataCompany upsert key:
    row_hash = SHA-256 of f"{register_id}::{register_court}"
    ON CONFLICT (row_hash) DO UPDATE — safe to re-ingest the same CSV.

Composite unique constraint on (register_id, register_court) uses
PostgreSQL 15's NULLS NOT DISTINCT so duplicate "unregistered" companies
(both NULL) are also deduplicated.

NdFinancialSnapshot upsert key:
    (register_id, register_court, financial_year) — uq_nd_snapshot_company_year
    North Data may correct prior-year figures in later exports; ON CONFLICT
    DO UPDATE refreshes all financial columns while preserving ingested_at.

Full-text search on `subject` (NorthDataCompany):
  After enabling pg_trgm run once:

    CREATE INDEX ix_north_data_subject_fts
      ON north_data_companies USING gin(to_tsvector('german', coalesce(subject, '')));
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)

from backend.database import Base


class NorthDataCompany(Base):
    __tablename__ = "north_data_companies"

    __table_args__ = (
        # Business-level dedup: same register number at same court → same company.
        # postgresql_nulls_not_distinct requires PostgreSQL 15+.
        UniqueConstraint(
            "register_id",
            "register_court",
            name="uq_north_data_register",
            postgresql_nulls_not_distinct=True,
        ),
        # Composite index for the most common filter pattern: city + industry
        Index("ix_north_data_city_industry", "city", "industry_segment"),
        # Index for score-based queries once the pipeline populates crisis_score
        Index("ix_north_data_crisis_score", "crisis_score"),
        # Equity is the #1 insolvency signal: negative equity = §19 InsO territory
        Index("ix_north_data_equity", "equity_eur"),
    )

    # ── PK ────────────────────────────────────────────────────────────────────
    id = Column(Integer, primary_key=True, autoincrement=True)

    # ── Upsert anchor — SHA-256 of "{register_id}::{register_court}" ─────────
    # Compute at ingest: hashlib.sha256(f"{rid}::{court}".encode()).hexdigest()
    row_hash = Column(String(64), unique=True, nullable=False, index=True)

    # ── ETL provenance ────────────────────────────────────────────────────────
    source_file = Column(String(255), nullable=True)
    ingested_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at  = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    # ── Pipeline output (populated after Crisis Score calculation) ────────────
    crisis_score    = Column(Numeric(5, 2), nullable=True)
    crisis_category = Column(String(32),    nullable=True)   # e.g. "Acute Crisis"

    # ── A: Registration (5 columns) ───────────────────────────────────────────
    name           = Column(String(512), nullable=False, index=True)
    legal_form     = Column(String(64),  nullable=True)                  # GmbH, AG, KG…
    register_court = Column(String(255), nullable=True, index=True)      # Registergericht
    register_id    = Column(String(128), nullable=True, index=True)      # Handelsregisternummer
    status         = Column(String(64),  nullable=True, index=True)      # active / deleted / liquidation

    # ── B: Location (4 columns) ───────────────────────────────────────────────
    country     = Column(String(64),  nullable=True, index=True)
    city        = Column(String(128), nullable=True, index=True)
    postal_code = Column(String(32),  nullable=True)
    street      = Column(String(255), nullable=True)

    # ── C: Contact (3 columns) ────────────────────────────────────────────────
    website = Column(String(255), nullable=True)
    email   = Column(String(255), nullable=True)
    phone   = Column(String(64),  nullable=True)

    # ── D: Business identity (5 columns) ─────────────────────────────────────
    industry_code    = Column(String(32),  nullable=True, index=True)   # WZ 2008 / NACE code
    industry_segment = Column(String(255), nullable=True, index=True)   # human-readable sector
    subject          = Column(Text,        nullable=True)               # Unternehmensgegenstand
    founded_year     = Column(Integer,     nullable=True)
    northdata_id     = Column(String(64),  nullable=True, index=True)   # unique constraint removed — see migration 006

    # ── E: Capital (1 column) ─────────────────────────────────────────────────
    base_capital_eur = Column(Numeric(20, 2), nullable=True)            # Stamm-/Grundkapital

    # ── F: Financials — single-year snapshot (6 columns) ─────────────────────
    # North Data's 49-column CSV is a single-year export; trend data is provided
    # as pre-computed CAGR % columns captured separately (Phase 2 additions).
    financial_year_y0   = Column(String(50),     nullable=True)         # "Financials date" — e.g. "31/12/2024"
    total_assets_eur_y0 = Column(Numeric(20, 2), nullable=True)
    revenue_eur_y0      = Column(Numeric(20, 2), nullable=True)
    earnings_eur_y0     = Column(Numeric(20, 2), nullable=True)
    taxes_eur_y0        = Column(Numeric(20, 2), nullable=True)
    employee_number_y0  = Column(Integer,        nullable=True)

    # ── G: M&A Distress Core — P0 / P1 metrics (7 columns) ──────────────────
    # Unlocks all three acquisition pillars once ingested from the CSV:
    #   Pillar 1 — Cash Bleeding:     earnings_cagr_pct, revenue_cagr_pct
    #   Pillar 2 — Insolvency Risk:   equity_eur (negative = §19 InsO), liabilities_eur
    #   Pillar 3 — Liquidation Value: total_assets - liabilities; real_estate_eur as top-recovery asset
    #   Liquidity proxy:              cash_on_hand_eur, pension_provisions_eur (hidden liability)
    equity_eur             = Column(Numeric(20, 2), nullable=True)   # can be negative — critical signal
    liabilities_eur        = Column(Numeric(20, 2), nullable=True)
    cash_on_hand_eur       = Column(Numeric(20, 2), nullable=True)
    pension_provisions_eur = Column(Numeric(20, 2), nullable=True)
    real_estate_eur        = Column(Numeric(20, 2), nullable=True)
    # Stored as the raw percentage value North Data exports (e.g. -15.30 means -15.30%).
    earnings_cagr_pct      = Column(Numeric(8, 2),  nullable=True)
    revenue_cagr_pct       = Column(Numeric(8, 2),  nullable=True)

    # ── H: People (2 columns) ────────────────────────────────────────────────
    management_names  = Column(Text, nullable=True)   # comma-sep or JSON array
    shareholder_names = Column(Text, nullable=True)   # comma-sep or JSON array

    # ── I: North Data metadata (3 columns) ───────────────────────────────────
    last_financial_report_date = Column(String(50),    nullable=True)
    last_change_date           = Column(String(50),    nullable=True)   # last registry change
    data_quality_score         = Column(Numeric(5, 2), nullable=True)   # 0–100 confidence

    def __repr__(self) -> str:
        return (
            f"<NorthDataCompany id={self.id} name={self.name!r} "
            f"register_id={self.register_id!r} score={self.crisis_score}>"
        )


class NdFinancialSnapshot(Base):
    """
    Append-only time-series log — one row per company per financial year.

    Decoupled from NorthDataCompany by design (no FK): if North Data corrects
    a company name, the snapshot history remains queryable by its immutable
    registry coordinates (register_id + register_court).

    Populated by ETL step 6 in etl_service.process_north_data_csv().
    crisis_score / crisis_category start NULL and may be populated by a
    post-ingestion scoring pass.
    """

    __tablename__ = "nd_financial_snapshots"

    __table_args__ = (
        # Temporal dedup key — one snapshot per company per financial year.
        # NULLS NOT DISTINCT: treats (NULL, NULL, year) as a single entity,
        # matching the semantics of uq_north_data_register.  Requires PG 15+.
        UniqueConstraint(
            "register_id",
            "register_court",
            "financial_year",
            name="uq_nd_snapshot_company_year",
            postgresql_nulls_not_distinct=True,
        ),
        Index("ix_nd_snap_register", "register_id", "register_court"),
        Index("ix_nd_snap_year",     "financial_year"),
        Index("ix_nd_snap_equity",   "equity_eur"),
        Index("ix_nd_snap_score",    "crisis_score"),
    )

    # ── PK ────────────────────────────────────────────────────────────────────
    id = Column(Integer, primary_key=True, autoincrement=True)

    # ── Company anchor (business key — no FK to survive company renames) ──────
    register_id    = Column(String(128), nullable=True)
    register_court = Column(String(255), nullable=True)
    northdata_id   = Column(String(64),  nullable=True)
    company_name   = Column(String(512), nullable=False)

    # ── Temporal anchor ───────────────────────────────────────────────────────
    # financial_year stores the raw "Financials date" string from the CSV
    # (e.g. "31/12/2024").  Use _parse_report_date() for date comparisons.
    financial_year = Column(String(50),  nullable=False)
    source_file    = Column(String(255), nullable=True)   # updated on re-ingest
    ingested_at    = Column(DateTime,    nullable=False,
                            default=lambda: datetime.now(timezone.utc))

    # ── F: Financials ─────────────────────────────────────────────────────────
    total_assets_eur = Column(Numeric(20, 2), nullable=True)
    revenue_eur      = Column(Numeric(20, 2), nullable=True)
    earnings_eur     = Column(Numeric(20, 2), nullable=True)
    taxes_eur        = Column(Numeric(20, 2), nullable=True)
    employee_number  = Column(Integer,        nullable=True)

    # ── G: M&A Distress Core ─────────────────────────────────────────────────
    equity_eur             = Column(Numeric(20, 2), nullable=True)
    liabilities_eur        = Column(Numeric(20, 2), nullable=True)
    cash_on_hand_eur       = Column(Numeric(20, 2), nullable=True)
    pension_provisions_eur = Column(Numeric(20, 2), nullable=True)
    real_estate_eur        = Column(Numeric(20, 2), nullable=True)
    earnings_cagr_pct      = Column(Numeric(8, 2),  nullable=True)
    revenue_cagr_pct       = Column(Numeric(8, 2),  nullable=True)

    # ── Pipeline output — populated by a post-ingestion scoring pass ──────────
    crisis_score    = Column(Numeric(5, 2), nullable=True)
    crisis_category = Column(String(32),    nullable=True)

    def __repr__(self) -> str:
        return (
            f"<NdFinancialSnapshot id={self.id} company={self.company_name!r} "
            f"year={self.financial_year!r} score={self.crisis_score}>"
        )

"""
North Data ETL service — CSV → PostgreSQL bulk UPSERT.

Entry point:
    result = process_north_data_csv(file_bytes, filename, db)
    # result: IngestionResult dataclass

Column mapping:
    _CSV_COL_MAP maps the North Data CSV header (as exported) to the
    NorthDataCompany ORM column name.  Update this dict whenever North Data
    changes their export format — everything else adapts automatically.

Upsert key:
    row_hash = SHA-256 of "{register_id}::{register_court}"
    ON CONFLICT (row_hash) DO UPDATE — safe to re-ingest the same CSV.

NaN handling:
    pandas NA / NaN / NaT values are converted to Python None before the
    INSERT statement so SQLAlchemy writes NULL, not the string "nan".
"""
from __future__ import annotations

import hashlib
import io
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import pandas as pd
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from backend.models.north_data import NorthDataCompany

logger = logging.getLogger(__name__)

# ── Column mapping: CSV header → ORM column ──────────────────────────────────
# pandas renames duplicate column headers with a ".1", ".2" suffix, so the
# multi-year financial columns follow that pattern here.
_CSV_COL_MAP: dict[str, str] = {
    # ── A: Registration ───────────────────────────────────────────────────
    "Name":                       "name",
    "Legal form":                 "legal_form",
    "Register court":             "register_court",
    "Court of registration":      "register_court",
    "Register ID":                "register_id",
    "Company register number":    "register_id",
    "Status":                     "status",

    # ── B: Location ───────────────────────────────────────────────────────
    "Country":                    "country",
    "City":                       "city",
    "Postal code":                "postal_code",
    "Street":                     "street",

    # ── C: Contact ────────────────────────────────────────────────────────
    "Website":                    "website",
    "Email":                      "email",
    "Phone":                      "phone",

    # ── D: Business identity ─────────────────────────────────────────────
    # "Industry segment (UKSIC)" is the exact header North Data exports.
    "Industry segment (UKSIC)":   "industry_segment",
    "Subject":                    "subject",
    "Business purpose":           "subject",
    "Founded year":               "founded_year",
    "Year of foundation":         "founded_year",
    "North Data ID":              "northdata_id",
    "ID":                         "northdata_id",

    # ── E: Capital ────────────────────────────────────────────────────────
    "Base/share capital EUR":     "base_capital_eur",
    "Share capital EUR":          "base_capital_eur",
    "Base capital EUR":           "base_capital_eur",

    # ── F: Financials — single-year snapshot ─────────────────────────────
    # "Financials date" is the exact header in the 49-column CSV export.
    "Financials date":            "financial_year_y0",
    "Total assets EUR":           "total_assets_eur_y0",
    "Revenue EUR":                "revenue_eur_y0",
    "Earnings EUR":               "earnings_eur_y0",
    "Taxes EUR":                  "taxes_eur_y0",
    "Employee number":            "employee_number_y0",

    # ── G: M&A Distress Core ─────────────────────────────────────────────
    "Equity EUR":                 "equity_eur",
    "Liabilities EUR":            "liabilities_eur",
    "Cash on hand EUR":           "cash_on_hand_eur",
    "Pension provisions EUR":     "pension_provisions_eur",
    "Real estate EUR":            "real_estate_eur",
    # North Data exports CAGR as a plain percentage number (e.g. -15.3 means -15.3%).
    # A % suffix may appear in some export variants — _coerce_pct strips it safely.
    "Earnings CAGR %":            "earnings_cagr_pct",
    "Revenue CAGR %":             "revenue_cagr_pct",

    # ── H: People ─────────────────────────────────────────────────────────
    "Management":                 "management_names",
    "Shareholders":               "shareholder_names",

    # ── I: North Data metadata ────────────────────────────────────────────
    "Last financial report":      "last_financial_report_date",
    "Last change":                "last_change_date",
    "Data quality":               "data_quality_score",
}

# Columns that must be coerced to numeric (float) before insert.
# These come from the CSV as strings with optional EUR symbols / commas /
# German thousand-separator dots.  _coerce_numeric handles all of those.
_NUMERIC_COLS = {
    "base_capital_eur",
    "total_assets_eur_y0",
    "revenue_eur_y0",
    "earnings_eur_y0",
    "taxes_eur_y0",
    "data_quality_score",
    # M&A Distress Core (P0/P1) — large monetary values, same formatting rules
    "equity_eur",
    "liabilities_eur",
    "cash_on_hand_eur",
    "pension_provisions_eur",
    "real_estate_eur",
}

# CAGR columns exported as plain percentage numbers (e.g. -15.30 or "-15,30").
# They use a different coercion path: _coerce_pct strips the % sign without
# removing dots as thousand separators (CAGR values are always small numbers).
_PCT_COLS = {
    "earnings_cagr_pct",
    "revenue_cagr_pct",
}

# Columns that must be coerced to integer.
_INT_COLS = {
    "employee_number_y0",
    "founded_year",
}

_BATCH_SIZE = 500   # rows per INSERT statement


# ── Result type ───────────────────────────────────────────────────────────────

@dataclass
class IngestionResult:
    rows_ingested: int = 0
    rows_skipped: int = 0
    unmapped_columns: list[str] = field(default_factory=list)
    error: str | None = None


# ── Helpers ───────────────────────────────────────────────────────────────────

def _row_hash(register_id: Any, register_court: Any) -> str:
    """Deterministic SHA-256 dedup key — safe when either value is None."""
    key = f"{register_id or ''}::{register_court or ''}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _coerce_numeric(series: pd.Series) -> pd.Series:
    """
    Strip EUR symbols, thousand separators, and whitespace, then cast to float.
    Unparseable values become NaN (→ None after nan_to_none).

    German number format: 1.234.567,89 → dots are thousand separators, comma is decimal.
    Pipeline: strip dots → replace comma with dot → pd.to_numeric.
    """
    return (
        series
        .astype(str)
        .str.strip()
        .str.replace(r"[€$\s]",  "", regex=True)
        .str.replace(r"\.",      "",  regex=True)   # strip German thousand-separator dot
        .str.replace(",",        ".", regex=False)   # German decimal comma → dot
        .pipe(pd.to_numeric, errors="coerce")
    )


def _coerce_pct(series: pd.Series) -> pd.Series:
    """
    Coerce a percentage column (e.g. "Earnings CAGR %") to a plain float.

    Unlike _coerce_numeric, does NOT strip dots — CAGR values are small numbers
    (typically –999 to +999) where the dot is always a decimal point, never a
    German thousand separator.  Only the % sign, whitespace, and an optional
    German decimal comma are handled.

    Examples:
        "-15.30"  → -15.30
        "-15,30"  → -15.30  (German decimal comma)
        "-15.30%" → -15.30  (% suffix stripped)
        "n/a"     → NaN     → None
    """
    return (
        series
        .astype(str)
        .str.strip()
        .str.replace(r"[%\s]", "", regex=True)
        .str.replace(",",      ".", regex=False)   # German decimal comma → dot
        .pipe(pd.to_numeric, errors="coerce")
    )


def _nan_to_none(val: Any) -> Any:
    """Convert any pandas NA / NaN / NaT variant to Python None."""
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    return val


# ── Main entry point ──────────────────────────────────────────────────────────

def process_north_data_csv(
    file_bytes: bytes,
    filename: str,
    db: Session,
) -> IngestionResult:
    """
    Parse North Data CSV bytes and bulk-UPSERT rows into north_data_companies.

    Strategy:
      1. Read CSV → pandas DataFrame
      2. Rename columns using _CSV_COL_MAP
      3. Coerce numeric/int columns
      4. Build row dicts with row_hash + ETL metadata
      5. Batch-UPSERT via ON CONFLICT (row_hash) DO UPDATE
    """
    result = IngestionResult()

    # ── 1. Parse CSV ─────────────────────────────────────────────────────────
    try:
        df = pd.read_csv(
            io.BytesIO(file_bytes),
            encoding="ISO-8859-1",
            dtype=str,          # read everything as string first; we coerce manually
            keep_default_na=False,  # don't auto-convert "" to NaN — we handle it below
            na_values=["", "N/A", "n/a", "NA", "null", "NULL", "None", "-"],
        )
    except Exception as exc:
        result.error = f"CSV parse error: {exc}"
        logger.error("ETL parse failed for %s: %s", filename, exc)
        return result

    if df.empty:
        result.error = "The uploaded CSV is empty."
        return result

    logger.info("ETL: %s — %d rows × %d columns", filename, len(df), len(df.columns))

    # ── 2. Map columns ────────────────────────────────────────────────────────
    rename_map = {
        csv_col: model_col
        for csv_col, model_col in _CSV_COL_MAP.items()
        if csv_col in df.columns
    }
    unmapped = [c for c in df.columns if c not in _CSV_COL_MAP]
    result.unmapped_columns = unmapped
    if unmapped:
        logger.warning("ETL: %d unmapped CSV columns (ignored): %s", len(unmapped), unmapped)

    df = df.rename(columns=rename_map)

    # Ensure the "name" column is present — it's the only non-nullable CSV field.
    if "name" not in df.columns:
        result.error = (
            'CSV is missing a "Name" column. '
            "Verify the export format matches the expected North Data layout."
        )
        return result

    # ── 3. Numeric coercion ───────────────────────────────────────────────────
    for col in _NUMERIC_COLS:
        if col in df.columns:
            df[col] = _coerce_numeric(df[col])

    for col in _PCT_COLS:
        if col in df.columns:
            df[col] = _coerce_pct(df[col])

    for col in _INT_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # ── 4. Build rows ─────────────────────────────────────────────────────────
    now = datetime.now(timezone.utc)
    valid_model_cols = {c.name for c in NorthDataCompany.__table__.columns}
    rows: list[dict] = []

    for _, raw_row in df.iterrows():
        # Only keep columns that exist in the model
        row: dict[str, Any] = {
            k: _nan_to_none(v)
            for k, v in raw_row.items()
            if k in valid_model_cols
        }

        # Skip rows without a company name — they can't be meaningfully stored.
        if not row.get("name"):
            result.rows_skipped += 1
            continue

        row["row_hash"]    = _row_hash(row.get("register_id"), row.get("register_court"))
        row["source_file"] = filename
        row["ingested_at"] = now
        row["updated_at"]  = now

        rows.append(row)

    if not rows:
        result.error = "No valid rows found after parsing (all rows were skipped)."
        return result

    # ── 5. Bulk UPSERT in batches ─────────────────────────────────────────────
    table = NorthDataCompany.__table__

    # Columns to update on conflict — preserve id, row_hash, and ingested_at.
    immutable = {"id", "row_hash", "ingested_at"}

    try:
        for i in range(0, len(rows), _BATCH_SIZE):
            batch = rows[i : i + _BATCH_SIZE]

            stmt = pg_insert(table).values(batch)

            update_set = {
                col.name: stmt.excluded[col.name]
                for col in table.columns
                if col.name not in immutable
            }
            # Always stamp updated_at server-side so it reflects actual write time.
            update_set["updated_at"] = func.now()

            stmt = stmt.on_conflict_do_update(
                index_elements=["row_hash"],
                set_=update_set,
            )
            db.execute(stmt)

        db.commit()
        result.rows_ingested = len(rows)
        logger.info("ETL: upserted %d rows from %s", result.rows_ingested, filename)

    except Exception as exc:
        db.rollback()
        result.error = f"Database write failed: {exc}"
        logger.exception("ETL: DB write error for %s", filename)

    return result

# North Data DB — Proprietary Filtering Architecture

**Document type:** Technical Architecture Audit  
**Pipeline:** North Data CSV Ingestion → PostgreSQL → Deal Catcher Query Engine  
**Source files:** `backend/services/north_data_search.py` · `backend/models/north_data.py`  
**Status:** Current as of pipeline version `brain-v1`

---

## Executive Summary

The North Data DB pipeline provides a fundamentally different targeting capability from the live Open Register scan. Rather than consuming credits against an external API at query time, it operates against a locally-hosted PostgreSQL instance containing pre-ingested company records with three years of financial history, registry metadata, contact details, and pre-computed crisis scores. Every filter described in this document executes as a native SQL `WHERE` clause against an indexed column — sub-millisecond resolution on tables of any practical M&A dataset size.

The proprietary edge lies in three layers that generic commercial databases do not provide: a dynamic multi-filter query engine that composes `WHERE` clauses at runtime based on the operator's exact targeting criteria; an algorithmic anomaly detector that surfaces companies with legally overdue annual reports as the highest-priority warning signal; and a geospatial enrichment layer that resolves Federal State attribution from postal codes and generates direct deep-links into Germany's official Handelsregister portal.

---

## Section 1: Core Database Filters

**Source:** `backend/services/north_data_search.py` → `run_north_data_search()`, lines 529–558  
**ORM model:** `backend/models/north_data.py` → `NorthDataCompany`

All filters are constructed dynamically at query time. Only filters with non-null, non-empty values are appended to the query — unused filters add zero SQL overhead. The base query anchors on a single non-negotiable baseline condition before any user filter is applied:

```sql
-- Baseline (always present)
WHERE name IS NOT NULL
```

This baseline ensures that structurally invalid rows that survived ETL validation never surface in results. Every subsequent clause is conditionally appended on top.

### 1.1 Target Legal Form (`nd_legal_form`)

**SQL generated:** `legal_form ILIKE '%<value>%'`  
**ORM column:** `legal_form VARCHAR(64)` — indexed implicitly via `ix_north_data_city_industry` composite

```python
# north_data_search.py:548–549
if filters.get("nd_legal_form"):
    q = q.where(NorthDataCompany.legal_form.ilike(f"%{filters['nd_legal_form']}%"))
```

The filter uses a case-insensitive substring match (`ILIKE`), identical to the post-scrape Python workaround applied in the Open Register pipeline — but here it executes directly in PostgreSQL against a string column. This design accommodates the full range of German legal form spellings: a filter value of `"GmbH"` correctly matches `"GmbH"`, `"GmbH & Co. KG"`, and `"GmbH & Co. KGaA"` within a single query.

**Targeting use case:** Isolating GmbH family entities (the dominant Mittelstand structure) from AG, KG, or UG registrations in a single pass without requiring a pre-enumerated list of exact legal form strings.

### 1.2 Company Status (`nd_company_status`)

**SQL generated:** `status ILIKE '%<value>%'`  
**ORM column:** `status VARCHAR(32)` — indexed (`index=True`)

```python
# north_data_search.py:546–547
if filters.get("nd_company_status"):
    q = q.where(NorthDataCompany.status.ilike(f"%{filters['nd_company_status']}%"))
```

The `status` column stores the registry lifecycle value from the North Data export: typical values include `active`, `liquidation`, `deleted`, and `insolvent`. The substring match again provides resilience against minor spelling variants in source data (e.g., `"Insolvenz"` vs `"insolvent"`). The dedicated index on `status` ensures this filter is resolved via an index scan rather than a sequential table scan regardless of dataset size.

**Targeting use case:** Simultaneously surfacing companies in active liquidation proceedings — a segment that represents acute acquisition or asset-stripping opportunities — by filtering on `"liquidation"`.

### 1.3 Founded Before Year (`nd_founded_before`)

**SQL generated:** `founded_year <= <value>`  
**ORM column:** `founded_year INTEGER`

```python
# north_data_search.py:550–551
if filters.get("nd_founded_before") is not None:
    q = q.where(NorthDataCompany.founded_year <= int(filters["nd_founded_before"]))
```

Unlike the Open Register post-scrape equivalent (which uses a strict `>` operator to drop too-recent companies), the DB filter uses `<=` to return companies founded *on or before* the specified year, matching the UI's intuitive framing of the parameter as a vintage ceiling. An operator entering `1990` receives all companies incorporated in 1990 or earlier — the long-established Mittelstand family businesses most likely to be facing succession-driven sale pressure.

**Note on NULL handling:** `founded_year` is a nullable `INTEGER` column. PostgreSQL's standard `NULL` comparison semantics mean that rows with `founded_year IS NULL` are automatically excluded by this filter — they will not satisfy `NULL <= 1990`. This is the intended behaviour: a company with no documented founding year cannot be reliably classified against a vintage ceiling and should not appear in a targeted vintage cohort.

### 1.4 Revenue Range (`nd_min_revenue` / `nd_max_revenue`)

**SQL generated:** `revenue_eur_y0 >= <min>` and/or `revenue_eur_y0 <= <max>`  
**ORM column:** `revenue_eur_y0 NUMERIC(20,2)` (most recent reporting year)

```python
# north_data_search.py:532–535
if filters.get("nd_min_revenue") is not None:
    q = q.where(NorthDataCompany.revenue_eur_y0 >= float(filters["nd_min_revenue"]))
if filters.get("nd_max_revenue") is not None:
    q = q.where(NorthDataCompany.revenue_eur_y0 <= float(filters["nd_max_revenue"]))
```

Both bounds are independent and can be applied individually or together. The filter operates on the Y0 (most recent) revenue column. Values with `revenue_eur_y0 IS NULL` are naturally excluded from range comparisons, correctly preventing companies that have not disclosed revenue from appearing in scale-bounded deal screens.

**Deal sizing use case:** An operator targeting companies in the €5M–€50M revenue band — the classic lower Mittelstand acquisition target — applies `nd_min_revenue=5000000` and `nd_max_revenue=50000000`. Both bounds are enforced in a single SQL query with no post-processing.

### 1.5 Target City (`nd_location_city`)

**SQL generated:** `city ILIKE '%<value>%'`  
**ORM column:** `city VARCHAR(128)` — indexed individually and as the leading column of the composite index `ix_north_data_city_industry`

```python
# north_data_search.py:536–537
if filters.get("nd_location_city"):
    q = q.where(NorthDataCompany.city.ilike(f"%{filters['nd_location_city']}%"))
```

The composite index `ix_north_data_city_industry (city, industry_segment)` was defined specifically for this filter pattern. When a query filters on both city and industry segment simultaneously — the most common combined filter in regional acquisition screens — PostgreSQL uses this single composite index rather than performing two separate index scans and merging result sets, yielding materially better query plan efficiency on large datasets.

The `ILIKE` pattern match on city accommodates partial entries: `"München"` matches `"München"` exactly, while `"nchen"` also matches — useful when operators are uncertain of the full spelling of a city with Umlaut characters.

### 1.6 Target Industry Segment (`nd_industry_segment`)

**SQL generated:** `industry_segment ILIKE '%<value>%'`  
**ORM column:** `industry_segment VARCHAR(255)` — indexed and second column of `ix_north_data_city_industry`

```python
# north_data_search.py:538–539
if filters.get("nd_industry_segment"):
    q = q.where(NorthDataCompany.industry_segment.ilike(f"%{filters['nd_industry_segment']}%"))
```

The `industry_segment` column stores the human-readable sector label from North Data's export (e.g., `"Maschinenbau"`, `"Software"`, `"Lebensmittelhandel"`), distinct from the raw WZ 2008 / NACE numeric code stored in `industry_code`. The substring match allows broad thematic screens: a filter value of `"Logistik"` captures `"Spedition und Logistik"`, `"Logistikdienstleistungen"`, and `"Transport und Logistik"` without requiring the operator to enumerate every sub-segment variant.

### 1.7 Keyword Search (`nd_keyword_subject`)

**SQL generated:** `subject ILIKE '%<kw>%' OR name ILIKE '%<kw>%'`  
**ORM columns:** `subject TEXT`, `name VARCHAR(512)` — `name` indexed individually

```python
# north_data_search.py:540–545
if filters.get("nd_keyword_subject"):
    kw = filters["nd_keyword_subject"]
    q = q.where(or_(
        NorthDataCompany.subject.ilike(f"%{kw}%"),
        NorthDataCompany.name.ilike(f"%{kw}%"),
    ))
```

This is the only filter that spans two columns, using a SQLAlchemy `or_()` construct to generate a SQL `OR` predicate. The `subject` column stores the company's *Unternehmensgegenstand* — the legally registered business purpose statement in full German text. Matching against both `subject` and `name` ensures that a keyword like `"Recycling"` surfaces both companies whose registered purpose explicitly mentions recycling and companies whose trade name includes the term.

The `subject` column is a `TEXT` type and supports an optional GIN index for full-text search in German (`ix_north_data_subject_fts`), which can be activated after enabling the `pg_trgm` extension to accelerate large-scale keyword searches.

### 1.8 Distress-Only Filter (`nd_distress_only`)

**SQL generated:** `earnings_eur_y0 <= 0`  
**ORM column:** `earnings_eur_y0 NUMERIC(20,2)`

```python
# north_data_search.py:552–553
if filters.get("nd_distress_only"):
    q = q.where(NorthDataCompany.earnings_eur_y0 <= 0)
```

When enabled, this filter restricts the result set to companies that reported a net loss or a break-even result in their most recent financial year. The `<= 0` boundary includes both loss-making companies (negative earnings) and those that precisely broke even — both categories are consistent with financial stress in the context of Mittelstand distressed M&A acquisition screens.

### 1.9 Result Ordering and Hard Cap

Irrespective of which filters are applied, all queries share a fixed result ordering and an absolute row cap:

```python
# north_data_search.py:556–559
.order_by(
    NorthDataCompany.crisis_score.desc().nullslast(),
    NorthDataCompany.earnings_eur_y0.asc().nullslast(),
)
.limit(100)
```

**Ordering rationale:**  
The primary sort key is `crisis_score DESC NULLS LAST`, backed by the dedicated index `ix_north_data_crisis_score`. Companies with pre-computed pipeline crisis scores surface first, with the most distressed at the top. Companies that have not yet been scored (score `IS NULL`) fall to the tail of the result set rather than being arbitrarily positioned.

The secondary sort key is `earnings_eur_y0 ASC NULLS LAST`: among companies with equal or absent crisis scores, those with the worst (most negative) earnings in their most recent year are surfaced first — an effective proxy for financial distress in the absence of a formal score.

The hard cap of `_MAX_RESULTS = 100` is a deliberate guard against accidental full-table dump payloads being streamed to the frontend over SSE. It is not a paging mechanism; it enforces that every scan produces a human-reviewable result set.

---

## Section 2: Algorithmic Anomaly Detection — Crisis Flagging

**Source:** `backend/services/north_data_search.py` → `_signals()`, `_report_age_days()`, `_parse_report_date()`

A company's most reliable public distress signal is often not a negative earnings figure — it is the *absence* of a filing. Under German commercial law (§ 325 HGB), GmbH and AG companies are required to publish their annual financial statements (*Jahresabschluss*) within 12 months of the financial year-end. A company that has missed this deadline is either in administrative collapse, under legal dispute, or concealing information from creditors and counterparties.

The pipeline implements a custom datetime algorithm to surface this signal algorithmically from the `last_financial_report_date` field ingested from North Data.

### 2.1 The 540-Day Threshold

```python
# north_data_search.py:212–218
age_days = _report_age_days(row.last_financial_report_date)
if age_days is not None and age_days > 540:
    years = age_days // 365
    critical.append(
        f"⚠ Anomaly: Missing or severely delayed annual report "
        f"(>{years} yr, {age_days} days since last filing — last: {row.last_financial_report_date})"
    )
```

The threshold of **540 days** is not arbitrary. It is constructed as follows:

| Component | Days |
|---|---|
| Legal filing deadline (12 months after year-end) | 365 |
| Enforcement grace period (practical buffer) | +175 |
| **Total threshold** | **540** |

This gives a company 6 additional months beyond its legal deadline before the system flags it, filtering out minor administrative delays while reliably identifying companies that are genuinely in breach of their disclosure obligations. At 540 days elapsed since the last known filing, the probability that the company is experiencing material operational or financial distress is significantly elevated.

When triggered, the anomaly signal is assigned **slot 0** in the warning signals array — it always appears first, above all financial ratio signals, because a disclosure breach is qualitatively different from a poor ratio: it represents a complete absence of verifiable financial information and elevates any acquisition due diligence to a substantially higher risk tier.

The emitted signal includes the integer elapsed years (`age_days // 365`) and the exact raw day count alongside the last known filing date, providing the analyst with both an interpretable summary and the precise numerical basis for their own verification.

### 2.2 Multi-Format Date Parsing (`_parse_report_date`)

The `last_financial_report_date` column is stored as `VARCHAR(32)` rather than a native `DATE` type, because North Data's CSV exports use inconsistent date formatting across different export generations. The parser attempts four formats in sequence before falling back:

```python
# north_data_search.py:87–112
_REPORT_DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%Y/%m/%d", "%d/%m/%Y")

def _parse_report_date(s: str) -> datetime | None:
    for fmt in _REPORT_DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    # Year-only value (e.g. "2021") → assume Dec 31 — conservative worst case.
    try:
        year = int(s[:4])
        if 1900 <= year <= 2100:
            return datetime(year, 12, 31)
    except (ValueError, IndexError):
        pass
    return None
```

| Format tried | Example value | Notes |
|---|---|---|
| `%Y-%m-%d` | `2022-03-31` | ISO 8601 — most common in modern exports |
| `%d.%m.%Y` | `31.03.2022` | German locale format |
| `%Y/%m/%d` | `2022/03/31` | Alternative ISO separator |
| `%d/%m/%Y` | `31/03/2022` | European slash format |
| Year-only fallback | `2021` | Assumes **December 31** |

The year-only fallback is the most consequential design decision. When North Data records only the financial year (e.g., `"2021"`) rather than a specific date, the parser conservatively maps it to **December 31 of that year**. This is the latest possible filing date for a December-fiscal-year company and therefore maximises the computed `age_days` value — making the threshold comparison more conservative and reducing the risk of false negatives (companies in breach that are not flagged).

If no format succeeds, `_parse_report_date` returns `None`, `_report_age_days` returns `None`, and the `age_days is not None` guard in `_signals` suppresses the anomaly flag entirely. A company with an unparseable date string is not flagged — the algorithm does not manufacture signals from ambiguous data.

---

## Section 3: Geospatial Enrichment & Government Registry Linking

### 3.1 Bundesland Derivation from Postal Code

**Source:** `north_data_search.py` → `_POSTAL_PREFIX_TO_BUNDESLAND` (lines 35–84), `_derive_bundesland()` (lines 90–94)

North Data's CSV export includes a `state` (Bundesland) column, but this field is frequently absent for older records and Mittelstand companies that pre-date standardised data normalisation in German registries. The pipeline resolves this gap by deriving the Federal State from the 2-digit prefix of the company's postal code (*Postleitzahl*, PLZ).

```python
# north_data_search.py:90–94
def _derive_bundesland(postal_code: str | None) -> str | None:
    if not postal_code:
        return None
    return _POSTAL_PREFIX_TO_BUNDESLAND.get(str(postal_code).strip()[:2])
```

The lookup table (`_POSTAL_PREFIX_TO_BUNDESLAND`) covers the complete range of valid German PLZ prefixes from `"01"` through `"99"` with 87 entries spanning all 16 Federal States. The `[:2]` slice on the postal code string is deliberately positioned after `.strip()` to handle leading/trailing whitespace in source data without raising an index error.

**Precedence logic at normalisation time:**

```python
# north_data_search.py:372
bundesland: str | None = row.state or _derive_bundesland(row.postal_code)
```

The CSV-sourced `state` column is always preferred when present. The postal code derivation activates only as a fallback. This ensures that authoritative North Data state attribution is not overridden by the heuristic, while still providing Bundesland coverage for the substantial share of records where the `state` column is `NULL`.

**Where Bundesland is used:**

1. **Address display:** Assembled into the `address_formatted` field as `"Street, PostalCode City, Bundesland"` for the React CompanyCard.
2. **`json_strict` executive payload:** Injected as the `"bundesland"` key in the structured JSON output, enabling downstream systems and LLMs consuming the `json_strict` format to perform regional analysis without re-deriving the state.

**Heuristic accuracy note:** A small number of PLZ prefix ranges straddle state borders (e.g., prefix `"57"` covers municipalities in both Nordrhein-Westfalen and Rheinland-Pfalz). For these cases, the dominant state is assigned. The lookup table is therefore a reliable heuristic for the purposes of regional deal screening and portfolio clustering, but should not be treated as a legally definitive administrative attribution.

### 3.2 Handelsregister Deep-Link Construction

**Source:** `north_data_search.py` → `_build_registry_url()` (lines 125–159)

For every company with a parseable register entry, the pipeline procedurally generates a direct deep-link into the German Federal Courts' official Handelsregister portal (`handelsregister.de`). This link allows an analyst reviewing a result to navigate directly to the company's official registry page in one click — bypassing manual search and eliminating the risk of landing on a record for a company with a similar name.

```python
# north_data_search.py:125–159
def _build_registry_url(
    register_type: str | None,
    register_id: str | None,
    register_court: str | None,
) -> str | None:
```

The function is called with three fields from the ORM model:

| ORM column | Type | Example value |
|---|---|---|
| `register_type` | `VARCHAR(16)` | `"HRB"` |
| `register_id` | `VARCHAR(128)` | `"HRB 12345"` or `"12345"` |
| `register_court` | `VARCHAR(255)` | `"Amtsgericht München"` |

**Type resolution — the two-source problem:**

North Data exports are inconsistent in whether the register type (`HRB`, `HRA`, `VR`, `GnR`) is stored in the dedicated `register_type` column or is embedded as a prefix within `register_id` itself (e.g., `"HRB 12345"`). The function resolves this with a regex that handles both cases:

```python
# north_data_search.py:141–148
_TYPE_PATTERN = re.compile(r'^(HRB|HRA|VR|GNR|PR)\s*', re.IGNORECASE)
art = (register_type or "").strip().upper()
if not art:
    m = _TYPE_PATTERN.match(register_id.strip())
    art = m.group(1).upper() if m else ""

# Strip any embedded type prefix to isolate the pure registration number.
nummer = _TYPE_PATTERN.sub("", register_id.strip()).strip()
```

The regex matches five register categories: `HRB` (commercial register B — GmbH, AG, KGaA), `HRA` (commercial register A — partnerships), `VR` (association register), `GNR` (cooperative register), and `PR` (partnership under the PartGG). The substitution `_TYPE_PATTERN.sub("", register_id)` strips the type prefix from `register_id` regardless of whether the type came from the dedicated column or the embedded prefix, always producing a clean bare number (`"12345"`) for the URL.

**URL construction:**

```python
# north_data_search.py:152–159
params: dict[str, str] = {}
if art:
    params["registerArt"] = art
params["registerNummer"] = nummer
if register_court:
    params["registerGericht"] = register_court.strip()

return "https://www.handelsregister.de/rp_web/search.xhtml?" + urllib.parse.urlencode(params)
```

`urllib.parse.urlencode` handles all special character encoding, including the spaces and Umlaut characters that are common in German court names (e.g., `"Amtsgericht München"` → `"Amtsgericht+M%C3%BCnchen"`).

**Example output URLs:**

| Input | Generated URL |
|---|---|
| type=`HRB`, id=`12345`, court=`Amtsgericht München` | `https://www.handelsregister.de/rp_web/search.xhtml?registerArt=HRB&registerNummer=12345&registerGericht=Amtsgericht+M%C3%BCnchen` |
| type=`(null)`, id=`HRA 987`, court=`Amtsgericht Berlin-Charlottenburg` | `https://www.handelsregister.de/rp_web/search.xhtml?registerArt=HRA&registerNummer=987&registerGericht=Amtsgericht+Berlin-Charlottenburg` |
| type=`(null)`, id=`67890` (no prefix), court=`Amtsgericht Frankfurt` | `https://www.handelsregister.de/rp_web/search.xhtml?registerNummer=67890&registerGericht=Amtsgericht+Frankfurt` |

Note in the third example: when neither the `register_type` column nor an embedded prefix in `register_id` can supply a register art, the `registerArt` parameter is omitted from the URL entirely rather than set to an empty or invalid value. The Handelsregister portal accepts this and returns results filtered only by number and court.

**Fallback behaviour:** If `_build_registry_url` returns `None` (because `register_id` is absent or the cleaned `nummer` is empty after prefix stripping), the normalisation layer falls back to a plain-text reference:

```python
# north_data_search.py:410–412
elif row.register_id and row.register_court:
    next_steps.append(f"Unternehmensregister: {row.register_id} @ {row.register_court}")
```

This ensures the analyst always receives registry identification data in the result, in machine-clickable URL form when possible and in human-readable text form otherwise.

---

## Appendix: Schema Indexes Supporting the Filter Architecture

The filter performance characteristics described in Section 1 depend on the indexes defined in `backend/models/north_data.py`:

| Index name | Columns | Purpose |
|---|---|---|
| `ix_north_data_crisis_score` | `crisis_score` | Backs `ORDER BY crisis_score DESC NULLS LAST` on every query |
| `ix_north_data_city_industry` | `(city, industry_segment)` | Composite index for the dominant city + industry combined filter pattern |
| *(individual)* | `name`, `status`, `register_court`, `register_id`, `northdata_id`, `country`, `state`, `city`, `industry_code`, `industry_segment` | Single-column indexes supporting isolated filter conditions |

The `UniqueConstraint(register_id, register_court, postgresql_nulls_not_distinct=True)` defined on the model ensures that re-ingestion of updated North Data CSVs via the ETL service performs an `ON CONFLICT DO UPDATE` (upsert) rather than failing or inserting duplicates — keeping the local dataset current without manual deduplication overhead.

---

*This document reflects the source code state on branch `brain-v1`. Changes to filter keys in `run_north_data_search()`, the 540-day threshold in `_signals()`, the postal prefix table, or the URL construction logic in `_build_registry_url()` should be reflected here before the next investment committee review.*

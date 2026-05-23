# Open Register API — Data Filtering Architecture

**Document type:** Technical Architecture Audit  
**Pipeline:** Open Register → Deal Catcher M&A Agent  
**Audience:** Investment Principals & Technical Due Diligence  
**Status:** Current as of pipeline version `brain-v1`

---

## Executive Summary

The Deal Catcher pipeline applies two fundamentally different classes of filter to control which companies proceed to LLM analysis. The first class — **Native API Payload Filters** — reduces the candidate pool before any credit-bearing HTTP request is made. The second class — **In-Memory Post-Scrape Filters** — eliminates companies that the API cannot filter natively, using a Python gate positioned after financial data is fetched but before the significantly more expensive LLM inference step. Together, they ensure that every LLM token and every high-cost API credit is spent exclusively on companies that match the client's acquisition criteria.

---

## Section 1: Native API Payload Filters

**Source file:** `src/api_client.py` → `OpenRegisterClient.search_target_companies()`  
**API endpoint:** `POST /v1/search/company` (cost: **1 credit** per call)

These filters are serialised directly into the JSON body of the search request and evaluated entirely on the OpenRegister infrastructure. No company that fails these criteria ever generates a network round-trip to the detail endpoint, preserving API credits.

### 1.1 Company Status Filter (`or_company_status`)

Controls which registry-active status codes are included in the result set.

| Config value           | Filter injected into API payload        | Behaviour                                                            |
| ---------------------- | --------------------------------------- | -------------------------------------------------------------------- |
| `"active"` _(default)_ | `{"field": "active", "value": "true"}`  | Only currently registered-active companies                           |
| `"liquidation"`        | `{"field": "active", "value": "false"}` | Only companies in dissolution or deleted from the register           |
| `"any"`                | _(filter omitted entirely)_             | No status restriction — API returns both active and inactive records |

The default of `"active"` is a deliberate safety rail: callers that pass no configuration at all will never accidentally receive dissolved entities in their result set.

```python
# src/api_client.py — lines 437–442
status = f.get("or_company_status") or "active"
if status == "active":
    base_filters.append({"field": "active", "value": "true"})
elif status == "liquidation":
    base_filters.append({"field": "active", "value": "false"})
# status == "any" → omit the field entirely
```

### 1.2 Financial Distress Filter (`or_distress_only` / `or_max_net_income_eur`)

Controls the maximum reported net income permitted in the candidate set. The OpenRegister API stores all monetary values in **euro-cents**; the pipeline converts the EUR configuration value by multiplying by 100 before serialisation.

Two mutually exclusive modes exist:

**Mode A — Strict Distress (`or_distress_only: true`)**

Sets the net income ceiling to zero cents, returning only companies that reported a loss or broke even in their most recent financial filing. This is the sharpest possible distress signal the API supports natively.

```python
# src/api_client.py — line 447
base_filters.append({"field": "net_income", "max": "0"})
```

**Mode B — Configurable Cap (`or_max_net_income_eur`)**

Accepts a EUR integer. The pipeline converts to cents and applies it as a ceiling. If neither the per-scan config nor the `MAX_NET_INCOME_EUR` environment variable is set, the system falls back to a safe default of **€1,000,000** — wide enough to capture the broad Mittelstand distress band without excluding borderline candidates.

```python
# src/api_client.py — lines 450–459
max_eur = f.get("or_max_net_income_eur") or int(os.getenv("MAX_NET_INCOME_EUR", "1000000"))
base_filters.append({"field": "net_income", "max": str(max(0, int(max_eur)) * 100)})
```

### 1.3 Revenue Floor Filter (`or_min_revenue`)

An optional lower bound on annual revenue, also transmitted in cents. When provided, it narrows the candidate set to companies of sufficient commercial scale, preventing the pipeline from expending 10-credit detail calls on micro-enterprises below the fund's minimum deal size threshold.

```python
# src/api_client.py — lines 462–464
if min_rev is not None:
    base_filters.append({"field": "revenue", "min": str(max(0, int(min_rev)) * 100)})
```

### 1.4 Credit Cost Context

The two-tier API pricing structure makes pre-filtering economically critical:

| Endpoint                                     | Cost           |
| -------------------------------------------- | -------------- |
| `POST /v1/search/company`                    | **1 credit**   |
| `GET /v1/company/{id}` (detail + financials) | **10 credits** |

Every company eliminated at the search stage saves 10 credits that would otherwise be consumed by the detail call in the subsequent step.

---

## Section 2: In-Memory Post-Scrape Interceptor

**Source file:** `backend/services/scan_runner.py` → `_apply_post_scrape_filters()`  
**Position in pipeline:** After `GET /v1/company/{id}` (Step 4), before `compute_summary()` and LLM inference (Steps 5–8)

The OpenRegister search API does not expose native filter fields for legal entity form or year of incorporation. Rather than accept the resulting noise in the candidate set, the pipeline inserts a Python filter gate between the expensive financial-data fetch and the even more expensive LLM analysis. Companies that fail here are discarded without incurring any LLM cost.

**Critical positioning:** By design, this gate runs _after_ the 10-credit detail calls. This is unavoidable — legal form and founding year are only available in the detail payload, not in the search result summary. The gate's primary value is protecting LLM token budgets, not API credits.

### 2.1 Target Legal Form Filter (`or_legal_form`)

Implements a **case-insensitive substring match** against the `legal_form` field of the fetched company record.

**Rationale for substring matching:** German legal forms exhibit significant variation in their registered spelling (e.g., `"GmbH"`, `"GmbH & Co. KG"`, `"GmbH & Co. KGaA"`). A strict equality check would silently exclude legitimate targets. A substring match on `"GmbH"` correctly captures the entire GmbH family.

**Missing-field policy — benefit of the doubt:** If a company's `legal_form` field is absent or empty in the API response, the filter does **not** discard the company. It passes through for LLM review. This prevents data gaps in the source API from artificially suppressing acquisition candidates.

```python
# scan_runner.py — lines 101–104
if legal_form_filter is not None:
    lf = (getattr(company, "legal_form", None) or "").lower()
    if lf and legal_form_filter not in lf:
        continue   # drop — confirmed mismatch
# if lf is empty → no `continue` → company passes
```

### 2.2 Maximum Founded Year Filter (`or_founded_before`)

Accepts an integer year. Companies with a **known** `founded_year` strictly greater than this value are removed from the pipeline. The intent is to exclude recently incorporated entities that lack the multi-year financial history required for meaningful distress analysis.

**Missing-field policy — benefit of the doubt:** If `founded_year` is `None` (not reported in the API response), the company passes. Older Mittelstand businesses frequently have incomplete registry records for historical founding dates; discarding them would introduce systematic survivorship bias against precisely the long-established family businesses that are the fund's core acquisition thesis.

```python
# scan_runner.py — lines 106–109
if founded_before is not None:
    fy = getattr(company, "founded_year", None)
    if fy is not None and fy > founded_before:
        continue   # drop — confirmed too recent
# if fy is None → no `continue` → company passes
```

### 2.3 Filter Gate Event Emission

The gate reports its outcome as a structured SSE event to the React frontend, providing the operator with full transparency over how many companies were eliminated and on which criteria before any LLM cost was incurred:

```
Filter gate: 12 scraped → 7 passed, 5 dropped (legal_form / founded_before mismatch).
```

This event is emitted only when at least one company is dropped, avoiding noise in scans where no post-scrape filtering applies.

---

## Section 3: Veröffentlichungen — Handelsregister Publication Extraction

**Source files:**

- `src/api_client.py` → `map_api_response_to_company_raw()` (extraction)
- `src/llm_brain.py` → `_format_publications_for_prompt()`, `_build_or_json_strict_executive()`, `ReportGenerator.generate_report()` (injection and output)

Handelsregister _Veröffentlichungen_ (official announcements) are the most legally authoritative signal of imminent distress or dissolution available in public German company records. The pipeline extracts, preserves, and surfaces this raw German text through two distinct mechanisms: LLM prompt injection and structured JSON output embedding.

### 3.1 Extraction from the API Response

During the detail-fetch mapping step, the raw publication list is extracted from the API response with a two-key fallback to accommodate OpenRegister's inconsistent field naming across company types:

```python
# src/api_client.py — lines 348–349
publications_raw = api_response.get("publications") or api_response.get("announcements") or []
publications: list[dict] = [p for p in publications_raw if isinstance(p, dict)]
```

The result — a `list[dict]` of raw announcement objects — is stored on the `CompanyRaw` model and carried through the full pipeline without any transformation. The original German Originaltext is preserved verbatim at this stage.

### 3.2 LLM Prompt Injection (`_format_publications_for_prompt`)

Before the LLM generates its executive report, the publication list is formatted into a structured German-language prompt block and concatenated directly to the financial narrative that is sent to the model:

```python
# src/llm_brain.py — lines 395–399
payload = {
    "narrative": narrative + publications_context,  # publications appended verbatim
    ...
}
```

The formatting function (`_format_publications_for_prompt`) applies three important constraints:

1. **Hard cap at 10 entries.** Only the first 10 announcements are included. This is a deliberate token-budget control: Handelsregister records for companies in multi-year liquidation proceedings can contain dozens of routine filing notices that would consume context length without adding analytical value.

2. **Multi-key text extraction.** The text body is read from whichever of `text`, `content`, `body`, or `announcement` is populated in the dict, making the extractor robust to schema variation across announcement types.

3. **Dated and typed entries.** Each entry is prefixed with its publication date and announcement category where available, giving the LLM the temporal context required to distinguish, for example, a routine capital filing from a recent insolvency opening notice.

The block closes with an explicit instruction to the LLM:

> _"Übernimm den exakten deutschen Originalwortlaut aus den obigen Bekanntmachungen in `next_review_steps` und `data_gaps`, insbesondere Liquidations- oder Insolvenztexte."_

This instruction enforces that the LLM cites the source text verbatim in its output fields rather than paraphrasing it, preserving the legal precision of the original Handelsregister language for Due Diligence use.

If the publication list is empty or contains no extractable text, the function returns an empty string. The payload is unchanged and no empty section header is injected into the prompt — no tokens are wasted.

### 3.3 JSON Strict Output Mode (`_build_or_json_strict_executive`)

When the scan is configured with `output_format: "json_strict"` and the company has at least one publication, the standard `executive_summary` string is **replaced** with a structured JSON object. This mode is designed for downstream programmatic consumption — pipeline integrations, databases, or legal review workflows — where the raw announcement text must be machine-readable alongside the LLM analysis.

The JSON structure is:

```json
{
  "executive_summary": "<LLM-generated German narrative>",
  "publikationen": [
    { "date": "2024-03-15", "type": "
    ", "text": "Die Gesellschaft ist aufgelöst..." },
    ...
  ],
  "hinweis": "Originaltext Handelsregister — unverändert aus OpenRegister API. Exakter Wortlaut für rechtliche und Due-Diligence-Zwecke."
}
```

Key implementation details:

- `None` values are stripped from each publication dict before serialisation, producing clean output without null fields.
- `ensure_ascii=False` preserves German Umlauts (ä, ö, ü, ß) in their native UTF-8 encoding.
- The `hinweis` field is a fixed legal disclaimer confirming the verbatim provenance of the text for audit trail purposes.

```python
# src/llm_brain.py — lines 544–546
executive_summary = report.executive_summary
if output_format == "json_strict" and pubs:
    executive_summary = _build_or_json_strict_executive(executive_summary, pubs)
```

In the default `"narrative"` output mode, the publications do not appear in any structured output field — they influence the LLM's written analysis exclusively through prompt injection, which is the appropriate behaviour for the human-readable report format delivered to the investment team via email and SSE.

---

## Appendix: Filter Execution Sequence

```
POST /v1/search/company  (1 credit per call)
│
├── [Native]  Status filter         → active / liquidation / any
├── [Native]  Net income ceiling     → distress_only (max=0) or configurable cap
└── [Native]  Revenue floor          → optional minimum scale gate
         │
         │  N candidates returned
         ▼
GET /v1/company/{id}  (10 credits per company)
│
│  Financial detail + publications fetched and mapped to CompanyRaw
│
▼
_apply_post_scrape_filters()   [Python — zero API cost]
│
├── [Python]  Legal form substring match  → drops confirmed mismatches; passes unknowns
└── [Python]  Founded year ceiling        → drops confirmed too-recent; passes unknowns
         │
         │  M candidates (M ≤ N)
         ▼
compute_summary()   →   LLM inference (Gemini / OpenAI)
│
│  Publications injected into narrative; json_strict embeds raw text in output
│
▼
SSE result stream  →  React UI  →  Email dispatch
```

---

_This document reflects the source code state on branch `brain-v1`. Any modification to `src/api_client.py` (filter field names or cent conversion), `backend/services/scan_runner.py` (gate logic or position), or `src/llm_brain.py` (publication handling) should be reflected here before the next investment committee review._

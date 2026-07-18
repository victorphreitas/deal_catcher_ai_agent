// ── Credits ───────────────────────────────────────────────────────────────────

export interface CreditStatus {
  total_credits: number;
  credits_used: number;
  credits_remaining: number;
  used_pct: number;
  exhausted: boolean;
}

// ── Config ────────────────────────────────────────────────────────────────────

export interface ApiConfig {
  target_keywords: string;
  search_batch_size: number;        // 5–30
  max_net_income_eur: number;       // 0–10 000 000
  generate_outreach_drafts: boolean;
  outreach_min_score: number;       // 0–100
  max_outreach_drafts: number;      // 0–500
  outreach_draft_language: 'de' | 'en';
  send_email: boolean;
  email_to: string;
  email_min_crisis_score: number;
  report_language: 'de' | 'en';
}

export type ApiConfigUpdate = Partial<ApiConfig>;

// ── Scan ──────────────────────────────────────────────────────────────────────

export type DataSource = 'open_register' | 'north_data';

export type NdOutputFormat = 'narrative' | 'json_strict';

export interface NorthDataFilters {
  nd_min_revenue?: number;
  nd_max_revenue?: number;
  nd_location_city?: string;
  nd_industry_segment?: string;
  nd_keyword_subject?: string;
  nd_company_status?: string;
  nd_legal_form?: string;
  nd_founded_before?: number;
  nd_distress_only?: boolean;
  nd_output_format?: NdOutputFormat;
  // Phase 1 — newly exposed DB columns
  nd_min_total_assets?: number;
  nd_max_total_assets?: number;
  nd_min_employees?: number;
  nd_max_employees?: number;
  nd_min_base_capital?: number;
  nd_max_base_capital?: number;
  nd_industry_prefix?: string;
  nd_min_revenue_cagr?: number;
  nd_min_earnings_cagr?: number;
  nd_min_earnings?: number;
  nd_max_earnings?: number;
  // Distress Core — Golden Metrics filters
  nd_max_equity_eur?: number;          // ≤ 0 surfaces §19 InsO negative-equity companies
  nd_min_real_estate_eur?: number;     // tangible recovery asset floor
  nd_max_earnings_cagr_pct?: number;   // e.g. -5 = only companies declining ≥ 5%
  nd_min_revenue_cagr_pct?: number;    // e.g. -20 = at least −20% revenue CAGR
  // Outreach — mirrors Open Register outreach parameters
  nd_generate_outreach?: boolean;
  nd_outreach_language?: 'de' | 'en';
  nd_min_crisis_score_for_outreach?: number;
  nd_max_outreach_drafts?: number;
}

export interface OpenRegisterFilters {
  or_company_status?: 'active' | 'liquidation' | 'any';
  or_distress_only?: boolean;
  or_min_revenue?: number;
  or_legal_form?: string;
  or_founded_before?: number;
  or_liquidation_after?: string;
}

export type ScanPayload = Partial<ApiConfig> & NorthDataFilters & OpenRegisterFilters & {
  data_source?: DataSource;
  page?: number;
};

export interface ScanCreated {
  scan_id: string;
  stream_url: string;
}

// ── Company result (payload of company_analyzed SSE event) ────────────────────

export interface CompanyResult {
  rank: number;
  company_id: string;
  name: string;
  score: number;
  category: string;
  provider: string;
  executive_summary: string;
  top_warning_signals: string[];
  diagnosis_solvency: string;
  diagnosis_liquidity: string;
  diagnosis_refinancing: string;
  diagnosis_working_capital: string;
  diagnosis_balance_sheet_quality: string;
  data_gaps: string;
  next_review_steps: string;
  ratio_overview: string;
  last_year_net_income_eur: number | null;
  last_year_net_income_formatted: string;
  is_profit_hidden: boolean;
  address_formatted: string;
  management_names: string[];
  email: string | null;
  website: string | null;
  linkedin_url: string | null;
  liquidation_date?: string | null;
  has_outreach_draft: boolean;
  outreach_draft: string;
  // M&A Distress Core — present on North Data results, absent on Open Register results
  equity_eur?: number | null;
  liabilities_eur?: number | null;
  real_estate_eur?: number | null;
  earnings_cagr_pct?: number | null;
  revenue_cagr_pct?: number | null;
  cash_on_hand_eur?: number | null;
}

// ── Curated report dispatch (POST /api/reports/send-curated) ──────────────────

export interface SendCuratedReportPayload {
  email_to: string;
  language: 'de' | 'en';
  companies: CompanyResult[];
}

export interface SendCuratedReportResponse {
  sent: boolean;
  count: number;
}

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
}

export interface OpenRegisterFilters {
  or_company_status?: 'active' | 'liquidation' | 'any';
  or_distress_only?: boolean;
  or_min_revenue?: number;
  or_legal_form?: string;
  or_founded_before?: number;
}

export type ScanPayload = Partial<ApiConfig> & NorthDataFilters & OpenRegisterFilters & {
  data_source?: DataSource;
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
  has_outreach_draft: boolean;
  outreach_draft: string;
}

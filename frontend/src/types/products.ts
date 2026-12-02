// Insurance Product Service types (SDD §3.10).

export type ProductLine = 'HEALTH' | 'LIFE' | 'MOTOR' | 'HOME';
export type ProductStatus = 'DRAFT' | 'ACTIVE' | 'INACTIVE';
export type VersionStatus = 'DRAFT' | 'PUBLISHED' | 'RETIRED';
export type FactorType = 'INTEGER' | 'DECIMAL' | 'BOOLEAN' | 'DATE' | 'ENUM' | 'TEXT';

export interface RatingFactor {
  key: string;
  label: string;
  type: FactorType;
  required?: boolean;
  min?: number;
  max?: number;
  allowed_values?: string[];
  derived_from?: string;
}

export interface Coverage {
  id: string;
  code: string;
  name: string;
  description: string;
  is_mandatory: boolean;
  sum_insured_min: number;
  sum_insured_max: number;
  sum_insured_step: number;
  deductible_amount: number | null;
  waiting_period_days: number | null;
  exclusions_text: string | null;
  display_order: number;
}

export interface RequiredDocument {
  document_type: string;
  is_mandatory: boolean;
  description: string;
  max_files: number;
}

export interface VersionPublic {
  id: string;
  version_no: number;
  status: VersionStatus;
  currency: string;
  term_months: number | null;
  renewal_window_days: number | null;
  quote_validity_days: number;
  description: string | null;
  terms_text: string | null;
  effective_from: string | null;
  rating_factors: RatingFactor[];
  coverages: Coverage[];
  required_documents: RequiredDocument[];
}

export type RuleType = 'BASE_RATE' | 'FIXED_BASE' | 'ADJUSTMENT' | 'MINIMUM_PREMIUM' | 'TAX_PERCENT';
export type Operator = 'EQ' | 'NEQ' | 'GT' | 'GTE' | 'LT' | 'LTE' | 'BETWEEN' | 'IN' | 'NOT_IN' | 'EXISTS';

export interface PremiumRule {
  id?: string;
  coverage_code: string | null;
  rule_type: RuleType;
  priority: number;
  factor_key: string | null;
  operator: Operator | null;
  comparison_value: unknown;
  adjustment_method: 'MULTIPLY' | 'ADD' | null;
  amount: string;
  description: string;
}

export interface EligibilityRule {
  id?: string;
  factor_key: string;
  operator: Operator;
  comparison_value: unknown;
  failure_code: string;
  failure_message: string;
  priority: number;
}

export interface VersionAdmin extends VersionPublic {
  product_id: string;
  premium_rules: PremiumRule[];
  eligibility_rules: EligibilityRule[];
  published_at: string | null;
  published_by: string | null;
  retired_at: string | null;
  based_on_version_id: string | null;
  created_at: string;
  updated_at: string;
  version: number;
}

export interface VersionListItem {
  id: string;
  version_no: number;
  status: VersionStatus;
  currency: string;
  term_months: number | null;
  effective_from: string | null;
  published_at: string | null;
  retired_at: string | null;
  based_on_version_id: string | null;
  created_at: string;
  version: number;
}

interface ProductBase {
  id: string;
  code: string;
  name: string;
  line: ProductLine;
  short_description: string;
  status: ProductStatus;
  current_version: { id: string; version_no: number; currency: string; term_months: number | null } | null;
  /** Admin-only fields. */
  status_reason?: string | null;
  is_synthetic?: boolean;
  created_at?: string;
}

export interface ProductSummary extends ProductBase {
  /** Admin-only: optimistic-lock version of the product row. */
  version?: number;
}

export interface ProductDetail extends ProductBase {
  version: VersionPublic | VersionAdmin | null;
  /** ADMIN: optimistic-lock version of the product row (IA-19). */
  product_version?: number;
}

export interface EligibilityFailure {
  rule_id: string;
  code: string;
  message: string;
}

export interface EligibilityResult {
  eligible: boolean;
  failures: EligibilityFailure[];
}

export interface AppliedAdjustment {
  rule_id: string;
  description: string;
  before: number;
  after: number;
}

export interface PremiumBreakdown {
  lines: {
    coverage_code: string;
    sum_insured: number;
    base_rule_id: string;
    base: number;
    adjustments: AppliedAdjustment[];
    amount: number;
  }[];
  product_adjustments: AppliedAdjustment[];
  minimum_premium_applied: boolean;
  subtotal: number;
  taxes: { rule_id: string; description: string; rate: string; amount: number }[];
  total: number;
  currency: string;
}

export type FactorValues = Record<string, string | number | boolean>;

export interface PricingInput {
  factors: FactorValues;
  applicant?: { date_of_birth: string } | null;
  coverages: { coverage_code: string; sum_insured: number }[];
}

export interface EstimateResult {
  eligibility: EligibilityResult;
  premium: PremiumBreakdown | null;
  is_estimate: true;
  product_version_id: string;
}

export type QuoteStatus = 'ISSUED' | 'EXPIRED' | 'ACCEPTED';

export interface Quote {
  id: string;
  quote_number: string;
  product_id: string;
  product_version_id: string;
  version_no: number;
  purpose: 'ESTIMATE' | 'APPLICATION' | 'RENEWAL';
  client_id: string | null;
  requested_by: string;
  requested_by_role: string;
  input_factors: Record<string, unknown>;
  selected_coverages: { coverage_id: string; code: string; sum_insured: number }[];
  premium_breakdown: PremiumBreakdown;
  total_premium: number;
  currency: string;
  status: 'ISSUED' | 'ACCEPTED';
  effective_status: QuoteStatus;
  valid_until: string;
  created_at: string;
}

export interface ProductStats {
  products_by_status: Record<ProductStatus, number>;
  quotes_last_30_days: { date: string; count: number }[];
  quotes_by_product: { product_id: string; name: string; count: number; accepted: number }[];
}

export interface ValidationResult {
  ready_to_publish: boolean;
  issues: { code: string; message: string }[];
}

export interface SimulationRun {
  version_id: string;
  version_no: number;
  eligibility: EligibilityResult;
  premium: PremiumBreakdown | null;
}

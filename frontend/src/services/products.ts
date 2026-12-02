// Insurance Product Service endpoints (SDD §3.10).
import type { Page } from '../types/api';
import type {
  Coverage,
  EligibilityResult,
  EligibilityRule,
  EstimateResult,
  PremiumRule,
  PricingInput,
  ProductDetail,
  ProductLine,
  ProductStats,
  ProductSummary,
  Quote,
  QuoteStatus,
  RatingFactor,
  RequiredDocument,
  SimulationRun,
  ValidationResult,
  VersionAdmin,
  VersionListItem,
} from '../types/products';
import { http } from './http';

const idem = (key: string) => ({ headers: { 'Idempotency-Key': key } });

export interface ProductFilters {
  line?: ProductLine | '';
  q?: string;
  status?: string;
  page?: number;
  page_size?: number;
  sort?: string;
}

const clean = <T extends object>(params: T) =>
  Object.fromEntries(Object.entries(params).filter(([, v]) => v !== '' && v !== undefined && v !== null));

export async function listProducts(filters: ProductFilters = {}): Promise<Page<ProductSummary>> {
  return (await http.get<Page<ProductSummary>>('/products', { params: clean(filters) })).data;
}

export async function getProduct(id: string, includeRules = false): Promise<ProductDetail> {
  return (await http.get<ProductDetail>(`/products/${id}`, { params: includeRules ? { include: 'rules' } : {} })).data;
}

export async function estimatePremium(productId: string, input: PricingInput): Promise<EstimateResult> {
  return (await http.post<EstimateResult>(`/products/${productId}/premium-estimate`, input)).data;
}

export async function checkEligibility(productId: string, input: Omit<PricingInput, 'coverages'>) {
  return (await http.post<EligibilityResult>(`/products/${productId}/eligibility-check`, input)).data;
}

export async function createQuote(productId: string, input: PricingInput, key: string): Promise<Quote> {
  return (await http.post<Quote>('/quotes', { product_id: productId, ...input }, idem(key))).data;
}

export async function listQuotes(
  params: { page?: number; page_size?: number; effective_status?: QuoteStatus | ''; product_id?: string } = {},
): Promise<Page<Quote>> {
  return (await http.get<Page<Quote>>('/quotes', { params: clean(params) })).data;
}

export async function getQuote(id: string): Promise<Quote> {
  return (await http.get<Quote>(`/quotes/${id}`)).data;
}

// ---- admin ----------------------------------------------------------------------------------
export async function productStats(): Promise<ProductStats> {
  return (await http.get<ProductStats>('/products/stats')).data;
}

export interface CreateProductInput {
  code: string;
  name: string;
  line: ProductLine;
  short_description: string;
  currency: string;
}

export async function createProduct(input: CreateProductInput, key: string) {
  return (await http.post<{ product: ProductSummary; draft_version: VersionAdmin }>('/products', input, idem(key)))
    .data;
}

export async function setProductStatus(id: string, status: 'ACTIVE' | 'INACTIVE', version: number, reason?: string) {
  return (await http.post<ProductSummary>(`/products/${id}/status`, { status, version, reason })).data;
}

export async function deleteProduct(id: string, version: number): Promise<void> {
  await http.delete(`/products/${id}`, { params: { version } });
}

export async function listVersions(productId: string): Promise<VersionListItem[]> {
  return (await http.get<{ items: VersionListItem[] }>(`/products/${productId}/versions`)).data.items;
}

export async function getVersion(productId: string, versionId: string): Promise<VersionAdmin> {
  return (await http.get<VersionAdmin>(`/products/${productId}/versions/${versionId}`)).data;
}

export async function newDraft(productId: string, key: string, copyFrom?: string): Promise<VersionAdmin> {
  const body = copyFrom ? { copy_from_version_id: copyFrom } : {};
  return (await http.post<VersionAdmin>(`/products/${productId}/versions`, body, idem(key))).data;
}

export interface VersionHeaderInput {
  version: number;
  currency?: string;
  term_months?: number | null;
  renewal_window_days?: number | null;
  quote_validity_days?: number;
  description?: string | null;
  terms_text?: string | null;
  effective_from?: string | null;
  rating_factors?: RatingFactor[];
}

const vurl = (p: string, v: string) => `/products/${p}/versions/${v}`;

export async function updateVersion(p: string, v: string, body: VersionHeaderInput): Promise<VersionAdmin> {
  return (await http.patch<VersionAdmin>(vurl(p, v), body)).data;
}

export type CoverageInput = Omit<Coverage, 'id'>;

export async function putCoverages(p: string, v: string, version: number, items: CoverageInput[]) {
  return (await http.put<VersionAdmin>(`${vurl(p, v)}/coverages`, { version, items })).data;
}

export async function putPremiumRules(p: string, v: string, version: number, items: PremiumRule[]) {
  const body = items.map(({ id: _id, ...rest }) => rest);
  return (await http.put<VersionAdmin>(`${vurl(p, v)}/premium-rules`, { version, items: body })).data;
}

export async function putEligibilityRules(p: string, v: string, version: number, items: EligibilityRule[]) {
  const body = items.map(({ id: _id, ...rest }) => rest);
  return (await http.put<VersionAdmin>(`${vurl(p, v)}/eligibility-rules`, { version, items: body })).data;
}

export async function putRequiredDocuments(p: string, v: string, version: number, items: RequiredDocument[]) {
  return (await http.put<VersionAdmin>(`${vurl(p, v)}/required-documents`, { version, items })).data;
}

export async function validateVersion(p: string, v: string, allowNoDocuments = false) {
  return (
    await http.post<ValidationResult>(`${vurl(p, v)}/validate`, null, {
      params: { allow_no_documents: allowNoDocuments },
    })
  ).data;
}

export async function simulateVersion(
  p: string,
  v: string,
  input: PricingInput & { compare_with_version_id?: string },
) {
  return (await http.post<{ result: SimulationRun; comparison: SimulationRun | null }>(`${vurl(p, v)}/simulate`, input))
    .data;
}

export async function publishVersion(
  p: string,
  v: string,
  body: { version: number; effective_from?: string; allow_no_documents?: boolean },
  key: string,
): Promise<VersionAdmin> {
  return (await http.post<VersionAdmin>(`${vurl(p, v)}/publish`, body, idem(key))).data;
}

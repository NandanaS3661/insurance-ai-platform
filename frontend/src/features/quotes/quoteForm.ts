// Pure helpers for the premium calculator (SDD §8.8 C-05): state, client-side checks, API input.
import type { FactorValues, PricingInput, RatingFactor, VersionPublic } from '../../types/products';

export type RawValue = string | boolean;

export interface CoverageChoice {
  selected: boolean;
  amount: number;
}

export interface QuoteFormState {
  values: Record<string, RawValue>;
  dob: string;
  coverages: Record<string, CoverageChoice>;
}

export const isDerived = (f: RatingFactor) => f.derived_from === 'applicant.date_of_birth';

export function initialState(version: VersionPublic, dob?: string | null): QuoteFormState {
  const values: Record<string, RawValue> = {};
  for (const f of version.rating_factors) {
    if (!isDerived(f)) values[f.key] = '';
  }
  const coverages: Record<string, CoverageChoice> = {};
  for (const c of version.coverages) {
    coverages[c.code] = { selected: c.is_mandatory, amount: c.sum_insured_min };
  }
  return { values, dob: dob ?? '', coverages };
}

/** Completed years between `dob` and `today` (same rule as the server, SDD §3.4). */
export function ageFrom(dob: string, today: Date = new Date()): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dob);
  if (!m) return null;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  let age = today.getFullYear() - y;
  const beforeBirthday = today.getMonth() + 1 < mo || (today.getMonth() + 1 === mo && today.getDate() < d);
  if (beforeBirthday) age -= 1;
  return age;
}

function checkNumber(f: RatingFactor, n: number): string | null {
  if (f.type === 'INTEGER' && !Number.isInteger(n)) return 'Enter a whole number';
  if (f.min !== undefined && n < f.min) return `Must be at least ${f.min}`;
  if (f.max !== undefined && n > f.max) return `Must be at most ${f.max}`;
  return null;
}

export interface BuildResult {
  input: PricingInput | null;
  /** Field key → message; keys are factor keys, "dob", or "coverage:<code>". */
  errors: Record<string, string>;
  /** True when something required has not been answered yet (not an error to shout about). */
  incomplete: boolean;
}

export function buildPricingInput(version: VersionPublic, state: QuoteFormState, today = new Date()): BuildResult {
  const errors: Record<string, string> = {};
  let incomplete = false;
  const factors: FactorValues = {};
  let applicant: PricingInput['applicant'] = null;

  for (const f of version.rating_factors) {
    if (isDerived(f)) {
      if (!state.dob) {
        if (f.required) incomplete = true;
        continue;
      }
      const age = ageFrom(state.dob, today);
      if (age === null || age < 0) {
        errors.dob = 'Enter a valid date of birth';
        continue;
      }
      const problem = checkNumber(f, age);
      if (problem) errors.dob = `Age ${age}: ${problem.toLowerCase()}`;
      applicant = { date_of_birth: state.dob };
      continue;
    }
    const raw = state.values[f.key];
    if (raw === '' || raw === undefined) {
      if (f.required) incomplete = true;
      continue;
    }
    if (f.type === 'INTEGER' || f.type === 'DECIMAL') {
      const n = Number(raw);
      if (raw === true || raw === false || Number.isNaN(n)) {
        errors[f.key] = 'Enter a number';
        continue;
      }
      const problem = checkNumber(f, n);
      if (problem) {
        errors[f.key] = problem;
        continue;
      }
      factors[f.key] = n;
    } else {
      factors[f.key] = raw;
    }
  }

  const coverages: PricingInput['coverages'] = [];
  for (const c of version.coverages) {
    const choice = state.coverages[c.code];
    if (!choice?.selected) continue;
    const offStep = (choice.amount - c.sum_insured_min) % c.sum_insured_step !== 0;
    if (choice.amount < c.sum_insured_min || choice.amount > c.sum_insured_max || offStep) {
      errors[`coverage:${c.code}`] = 'Choose an amount from the slider';
      continue;
    }
    coverages.push({ coverage_code: c.code, sum_insured: choice.amount });
  }
  if (coverages.length === 0) incomplete = true;

  const ok = !incomplete && Object.keys(errors).length === 0;
  return { input: ok ? { factors, applicant, coverages } : null, errors, incomplete };
}

/** Map server 422 details (`factors.x`, `applicant.date_of_birth`, `coverages[i].sum_insured`) to form keys. */
export function serverFieldKey(field: string | null | undefined, input: PricingInput | null): string | null {
  if (!field) return null;
  if (field.startsWith('factors.')) return field.slice('factors.'.length);
  if (field.startsWith('applicant.')) return 'dob';
  const m = /^coverages\[(\d+)]/.exec(field);
  if (m && input) {
    const c = input.coverages[Number(m[1])];
    return c ? `coverage:${c.coverage_code}` : null;
  }
  return null;
}

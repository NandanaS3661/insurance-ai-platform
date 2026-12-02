// Unit tests for the calculator's form logic (C-05) and formatting helpers.
import { describe, expect, it } from 'vitest';
import { ageFrom, buildPricingInput, initialState, serverFieldKey } from '../src/features/quotes/quoteForm';
import type { VersionPublic } from '../src/types/products';
import { formatCompactMoney, formatMoney, humanize } from '../src/utils/format';
import { lastNDays } from '../src/utils/series';

export const VERSION: VersionPublic = {
  id: 'v1',
  version_no: 1,
  status: 'PUBLISHED',
  currency: 'INR',
  term_months: 12,
  renewal_window_days: 30,
  quote_validity_days: 30,
  description: null,
  terms_text: null,
  effective_from: '2026-01-01',
  rating_factors: [
    {
      key: 'applicant_age',
      label: 'Age',
      type: 'INTEGER',
      required: true,
      min: 0,
      max: 120,
      derived_from: 'applicant.date_of_birth',
    },
    { key: 'tobacco_user', label: 'Uses tobacco', type: 'BOOLEAN', required: true },
    { key: 'city_tier', label: 'City', type: 'ENUM', allowed_values: ['TIER_1', 'TIER_2'] },
  ],
  coverages: [
    {
      id: 'c1',
      code: 'HOSP',
      name: 'Hospitalisation',
      description: 'In-patient',
      is_mandatory: true,
      sum_insured_min: 100000,
      sum_insured_max: 1000000,
      sum_insured_step: 50000,
      deductible_amount: null,
      waiting_period_days: null,
      exclusions_text: null,
      display_order: 1,
    },
    {
      id: 'c2',
      code: 'OPD',
      name: 'Out-patient',
      description: 'Visits',
      is_mandatory: false,
      sum_insured_min: 10000,
      sum_insured_max: 50000,
      sum_insured_step: 10000,
      deductible_amount: null,
      waiting_period_days: null,
      exclusions_text: null,
      display_order: 2,
    },
  ],
  required_documents: [],
};

describe('ageFrom', () => {
  const today = new Date(2026, 3, 12); // 12 Apr 2026
  it.each([
    ['1990-04-12', 36],
    ['1990-04-13', 35],
    ['2000-02-29', 26],
    ['not-a-date', null],
  ])('%s → %s', (dob, age) => expect(ageFrom(dob, today)).toBe(age));
});

describe('buildPricingInput', () => {
  const today = new Date(2026, 3, 12);

  it('pre-selects mandatory coverages at their minimum', () => {
    const s = initialState(VERSION, '1990-04-12');
    expect(s.coverages).toEqual({ HOSP: { selected: true, amount: 100000 }, OPD: { selected: false, amount: 10000 } });
    expect(s.dob).toBe('1990-04-12');
  });

  it('is incomplete until required answers are given', () => {
    const r = buildPricingInput(VERSION, initialState(VERSION), today);
    expect(r.input).toBeNull();
    expect(r.incomplete).toBe(true);
    expect(r.errors).toEqual({});
  });

  it('builds the API input with the date of birth instead of the derived age', () => {
    const s = initialState(VERSION, '1990-04-12');
    s.values.tobacco_user = false;
    s.coverages.OPD = { selected: true, amount: 20000 };
    expect(buildPricingInput(VERSION, s, today).input).toEqual({
      factors: { tobacco_user: false },
      applicant: { date_of_birth: '1990-04-12' },
      coverages: [
        { coverage_code: 'HOSP', sum_insured: 100000 },
        { coverage_code: 'OPD', sum_insured: 20000 },
      ],
    });
  });

  it('flags an off-step sum insured and an impossible age', () => {
    const s = initialState(VERSION, '1800-01-01');
    s.values.tobacco_user = true;
    s.coverages.HOSP.amount = 125000;
    const r = buildPricingInput(VERSION, s, today);
    expect(r.input).toBeNull();
    expect(r.errors['coverage:HOSP']).toBe('Choose an amount from the slider');
    expect(r.errors.dob).toMatch(/^Age 226: must be at most 120$/);
  });

  it('maps server field paths back to form fields', () => {
    const input = { factors: {}, coverages: [{ coverage_code: 'OPD', sum_insured: 1 }] };
    expect(serverFieldKey('factors.tobacco_user', input)).toBe('tobacco_user');
    expect(serverFieldKey('applicant.date_of_birth', input)).toBe('dob');
    expect(serverFieldKey('coverages[0].sum_insured', input)).toBe('coverage:OPD');
    expect(serverFieldKey('coverages', input)).toBeNull();
  });
});

describe('formatting', () => {
  it('formats Indian currency', () => {
    expect(formatMoney(937500, 'INR')).toBe('₹9,37,500.00');
    expect(formatCompactMoney(500000)).toBe('₹5L');
    expect(formatCompactMoney(15000000)).toBe('₹1.5Cr');
    expect(humanize('MANDATORY_COVERAGE_MISSING')).toBe('Mandatory coverage missing');
  });

  it('fills a 30-day window with zeros', () => {
    const days = lastNDays([{ date: '2026-04-10', count: 3 }], 3, new Date(Date.UTC(2026, 3, 11)));
    expect(days.map((d) => d.value)).toEqual([0, 3, 0]);
  });
});

// Pure helpers for the product editor (AD-06).
import { toApiError } from '../../services/errors';

/** "items[2].amount" → "Row 3 · amount". */
export function describeField(field: string | null | undefined): string {
  if (!field) return '';
  const m = /^items\[(\d+)]\.?(.*)$/.exec(field);
  if (m) return `Row ${Number(m[1]) + 1}${m[2] ? ` · ${m[2].replaceAll('_', ' ')}` : ''}`;
  if (field === 'items') return 'List';
  return field.replaceAll('_', ' ');
}

/** Rows that the server rejected, by index (for highlighting). */
export function badRows(error: unknown): Set<number> {
  const out = new Set<number>();
  if (!error) return out;
  for (const d of toApiError(error).details) {
    const m = /^items\[(\d+)]/.exec(d.field ?? '');
    if (m) out.add(Number(m[1]));
  }
  return out;
}

/** Row indexes from ``rating_factors[i]`` errors (PR-14). */
export function badRowsFrom(error: unknown): number[] {
  return toApiError(error)
    .details.map((d) => /^rating_factors\[(\d+)]/.exec(d.field ?? ''))
    .filter((m): m is RegExpExecArray => m !== null)
    .map((m) => Number(m[1]));
}

/** Text box value → JSON value: numbers, true/false, [arrays] parse as JSON; anything else is a string. */
export function parseValue(text: string): unknown {
  const t = text.trim();
  if (t === '') return null;
  try {
    return JSON.parse(t);
  } catch {
    return t;
  }
}

export function showValue(value: unknown): string {
  if (value === null || value === undefined) return '';
  return typeof value === 'string' ? value : JSON.stringify(value);
}

export const OPERATOR_LABEL: Record<string, string> = {
  EQ: 'equals',
  NEQ: 'does not equal',
  GT: 'greater than',
  GTE: 'at least',
  LT: 'less than',
  LTE: 'at most',
  BETWEEN: 'between',
  IN: 'is one of',
  NOT_IN: 'is not one of',
  EXISTS: 'is answered',
};

export function valueHint(op: string): string {
  if (op === 'BETWEEN') return 'e.g. [18, 65]';
  if (op === 'IN' || op === 'NOT_IN') return 'e.g. ["TIER_1", "TIER_2"]';
  if (op === 'EXISTS') return 'true or false';
  return 'e.g. 50, true or TIER_1';
}

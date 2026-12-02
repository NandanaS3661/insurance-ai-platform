// Display formatting (SDD §8.4): en-IN, Asia/Kolkata, currency from the record.

const moneyFormatters = new Map<string, Intl.NumberFormat>();

export function formatMoney(value: number | null | undefined, currency = 'INR', fractionDigits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  const key = `${currency}:${fractionDigits}`;
  let fmt = moneyFormatters.get(key);
  if (!fmt) {
    fmt = new Intl.NumberFormat('en-IN', {
      style: 'currency',
      currency,
      minimumFractionDigits: fractionDigits,
      maximumFractionDigits: fractionDigits,
    });
    moneyFormatters.set(key, fmt);
  }
  return fmt.format(value);
}

/** Compact amounts for sliders and chips: ₹5L, ₹1.5Cr. */
export function formatCompactMoney(value: number, currency = 'INR'): string {
  if (currency === 'INR') {
    if (value >= 1e7) return `₹${trim(value / 1e7)}Cr`;
    if (value >= 1e5) return `₹${trim(value / 1e5)}L`;
    if (value >= 1e3) return `₹${trim(value / 1e3)}K`;
  }
  return formatMoney(value, currency, 0);
}

const trim = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, ''));

export function formatNumber(value: number): string {
  return new Intl.NumberFormat('en-IN').format(value);
}

const dateFmt = new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium' });
const dateTimeFmt = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  dateStyle: 'medium',
  timeStyle: 'short',
});

export function formatDate(value: string | null | undefined): string {
  if (!value) return '—';
  // Plain dates (YYYY-MM-DD) are calendar dates, not instants.
  const d = /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T12:00:00+05:30`) : new Date(value);
  return dateFmt.format(d);
}

export function formatDateTime(value: string | null | undefined): string {
  return value ? dateTimeFmt.format(new Date(value)) : '—';
}

/** "in 12 days", "3 days ago". */
export function relativeDays(value: string, now: Date = new Date()): string {
  const days = Math.round((new Date(value).getTime() - now.getTime()) / 86_400_000);
  const rtf = new Intl.RelativeTimeFormat('en-IN', { numeric: 'auto' });
  return rtf.format(days, 'day');
}

export function humanize(code: string): string {
  const s = code.replaceAll('_', ' ').toLowerCase();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export const LINE_LABEL: Record<string, string> = {
  HEALTH: 'Health',
  LIFE: 'Life',
  MOTOR: 'Motor',
  HOME: 'Home',
};

import type { BarDatum } from '../components/data/BarChart';

/** Fill missing days with zero so the chart shows the full window. */
export function lastNDays(points: { date: string; count: number }[], days = 30, today = new Date()): BarDatum[] {
  const byDate = new Map(points.map((p) => [p.date, p.count]));
  const out: BarDatum[] = [];
  for (let i = days - 1; i >= 0; i--) {
    const d = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() - i));
    const iso = d.toISOString().slice(0, 10);
    const label = d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' });
    const value = byDate.get(iso) ?? 0;
    out.push({ label, value, title: `${label}: ${value}` });
  }
  return out;
}

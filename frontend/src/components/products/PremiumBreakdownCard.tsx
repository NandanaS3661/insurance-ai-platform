// PremiumBreakdown (SDD §8.5): every applied rule, subtotal, taxes and an animated total.
import { Box, Divider, Stack, Typography } from '@mui/material';
import { useCountUp } from '../../hooks/useCountUp';
import type { PremiumBreakdown } from '../../types/products';
import { formatMoney } from '../../utils/format';

function Row({ label, value, strong, muted }: { label: string; value: string; strong?: boolean; muted?: boolean }) {
  return (
    <Stack direction="row" sx={{ justifyContent: 'space-between', gap: 2, py: 0.25 }}>
      <Typography
        variant="body2"
        color={muted ? 'text.secondary' : 'text.primary'}
        sx={{ fontWeight: strong ? 600 : 400 }}
      >
        {label}
      </Typography>
      <Typography
        variant="body2"
        color={muted ? 'text.secondary' : 'text.primary'}
        sx={{ fontWeight: strong ? 600 : 400, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}
      >
        {value}
      </Typography>
    </Stack>
  );
}

export function AnimatedTotal({ value, currency }: { value: number; currency: string }) {
  const shown = useCountUp(value, 450);
  return <>{formatMoney(shown, currency)}</>;
}

export function PremiumBreakdownCard({
  breakdown,
  coverageNames,
}: {
  breakdown: PremiumBreakdown;
  coverageNames?: Record<string, string>;
}) {
  const c = breakdown.currency;
  return (
    <Box>
      {breakdown.lines.map((line) => (
        <Box key={line.coverage_code} sx={{ mb: 1.5 }}>
          <Row
            label={`${coverageNames?.[line.coverage_code] ?? line.coverage_code} · cover ${formatMoney(line.sum_insured, c, 0)}`}
            value={formatMoney(line.amount, c)}
            strong
          />
          <Row label="Base premium" value={formatMoney(line.base, c)} muted />
          {line.adjustments.map((a) => (
            <Row
              key={a.rule_id}
              label={`↳ ${a.description}`}
              value={`${a.after >= a.before ? '+' : '−'}${formatMoney(Math.abs(a.after - a.before), c)}`}
              muted
            />
          ))}
        </Box>
      ))}
      {breakdown.product_adjustments.map((a) => (
        <Row
          key={a.rule_id}
          label={a.description}
          value={`${a.after >= a.before ? '+' : '−'}${formatMoney(Math.abs(a.after - a.before), c)}`}
        />
      ))}
      {breakdown.minimum_premium_applied && <Row label="Minimum premium applied" value="✓" muted />}
      <Divider sx={{ my: 1 }} />
      <Row label="Subtotal" value={formatMoney(breakdown.subtotal, c)} />
      {breakdown.taxes.map((t) => (
        <Row
          key={t.rule_id}
          label={`${t.description} (${(Number(t.rate) * 100).toFixed(2).replace(/\.?0+$/, '')}%)`}
          value={formatMoney(t.amount, c)}
        />
      ))}
      <Divider sx={{ my: 1 }} />
      <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'baseline' }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>
          Total premium
        </Typography>
        <Typography
          variant="h5"
          component="p"
          color="primary"
          sx={{ fontWeight: 800, fontVariantNumeric: 'tabular-nums' }}
        >
          <AnimatedTotal value={breakdown.total} currency={c} />
        </Typography>
      </Stack>
    </Box>
  );
}

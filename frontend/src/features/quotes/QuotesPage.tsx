// C-05a Saved quotes (SDD §8.8): status tabs, expandable rows with the full premium breakdown.
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import ReceiptLongIcon from '@mui/icons-material/ReceiptLong';
import {
  Box,
  Button,
  Card,
  CardActionArea,
  CardContent,
  Collapse,
  Grid,
  Pagination,
  Skeleton,
  Stack,
  Tab,
  Tabs,
  Typography,
} from '@mui/material';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { PageHeader } from '../../components/data/PageHeader';
import { StatusChip } from '../../components/data/StatusChip';
import { EmptyState } from '../../components/feedback/EmptyState';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { PremiumBreakdownCard } from '../../components/products/PremiumBreakdownCard';
import { listQuotes } from '../../services/products';
import type { Quote, QuoteStatus } from '../../types/products';
import { formatDate, formatDateTime, formatMoney, humanize, relativeDays } from '../../utils/format';
import { useProductNames } from './useProductNames';

const PAGE_SIZE = 10;
const TABS: { value: QuoteStatus | ''; label: string }[] = [
  { value: '', label: 'All' },
  { value: 'ISSUED', label: 'Valid' },
  { value: 'EXPIRED', label: 'Expired' },
  { value: 'ACCEPTED', label: 'Used' },
];

export function QuotesPage() {
  const [status, setStatus] = useState<QuoteStatus | ''>('');
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const names = useProductNames();
  const quotes = useQuery({
    queryKey: ['quotes', status, page],
    queryFn: () => listQuotes({ effective_status: status, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
  const pages = quotes.data ? Math.max(1, Math.ceil(quotes.data.total / PAGE_SIZE)) : 1;

  return (
    <>
      <PageHeader
        title="My quotes"
        subtitle="Prices you saved. A quote holds its price until it expires."
        actions={
          <Button variant="contained" component={RouterLink} to="/client/products">
            New quote
          </Button>
        }
      />
      <Tabs
        value={status}
        onChange={(_, v: QuoteStatus | '') => {
          setStatus(v);
          setPage(1);
          setOpen(null);
        }}
        sx={{ mb: 2 }}
      >
        {TABS.map((t) => (
          <Tab key={t.label} value={t.value} label={t.label} />
        ))}
      </Tabs>
      {quotes.isError && <ErrorAlert error={quotes.error} onRetry={() => quotes.refetch()} />}
      {quotes.isPending ? (
        <Stack spacing={2}>
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} variant="rounded" height={88} />
          ))}
        </Stack>
      ) : quotes.data?.items.length === 0 ? (
        <EmptyState
          title="No saved quotes"
          description={status ? 'Nothing in this tab.' : 'Pick a product and save a price you like.'}
          action={
            <Button variant="contained" component={RouterLink} to="/client/products">
              Browse products
            </Button>
          }
        />
      ) : (
        <Stack spacing={2} sx={{ opacity: quotes.isPlaceholderData ? 0.6 : 1 }}>
          {quotes.data?.items.map((q) => (
            <QuoteRow
              key={q.id}
              quote={q}
              productName={names[q.product_id] ?? 'Insurance product'}
              open={open === q.id}
              onToggle={() => setOpen(open === q.id ? null : q.id)}
            />
          ))}
        </Stack>
      )}
      {pages > 1 && (
        <Stack sx={{ alignItems: 'center', mt: 3 }}>
          <Pagination count={pages} page={page} onChange={(_, p) => setPage(p)} color="primary" />
        </Stack>
      )}
    </>
  );
}

function QuoteRow({
  quote: q,
  productName,
  open,
  onToggle,
}: {
  quote: Quote;
  productName: string;
  open: boolean;
  onToggle: () => void;
}) {
  const validity =
    q.effective_status === 'ISSUED'
      ? `Valid until ${formatDate(q.valid_until)} (${relativeDays(q.valid_until)})`
      : q.effective_status === 'EXPIRED'
        ? `Expired ${formatDate(q.valid_until)}`
        : 'Used for an application';
  return (
    <Card variant="outlined" sx={{ borderColor: open ? 'primary.main' : 'divider', transition: 'border-color .2s' }}>
      <CardActionArea onClick={onToggle} aria-expanded={open}>
        <CardContent>
          <Grid container spacing={2} sx={{ alignItems: 'center' }}>
            <Grid size={{ xs: 12, sm: 5 }}>
              <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
                <ReceiptLongIcon color="primary" />
                <Box>
                  <Typography sx={{ fontWeight: 700 }}>{productName}</Typography>
                  <Typography variant="body2" color="text.secondary">
                    {q.quote_number} · {formatDateTime(q.created_at)}
                  </Typography>
                </Box>
              </Stack>
            </Grid>
            <Grid size={{ xs: 6, sm: 3 }}>
              <Typography variant="h6" component="p" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                {formatMoney(q.total_premium, q.currency)}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                Total premium
              </Typography>
            </Grid>
            <Grid size={{ xs: 6, sm: 4 }}>
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center', justifyContent: { sm: 'flex-end' } }}>
                <Box sx={{ textAlign: { sm: 'right' } }}>
                  <StatusChip status={q.effective_status} />
                  <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>
                    {validity}
                  </Typography>
                </Box>
                <ExpandMoreIcon sx={{ transform: open ? 'rotate(180deg)' : 'none', transition: 'transform .2s' }} />
              </Stack>
            </Grid>
          </Grid>
        </CardContent>
      </CardActionArea>
      <Collapse in={open} unmountOnExit>
        <CardContent sx={{ borderTop: 1, borderColor: 'divider', bgcolor: 'action.hover' }}>
          <Grid container spacing={3}>
            <Grid size={{ xs: 12, md: 5 }}>
              <Typography variant="subtitle2" sx={{ mb: 1 }}>
                Your answers
              </Typography>
              {Object.entries(q.input_factors).map(([k, v]) => (
                <Typography key={k} variant="body2">
                  {humanize(k)}: <strong>{typeof v === 'boolean' ? (v ? 'Yes' : 'No') : String(v)}</strong>
                </Typography>
              ))}
              <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
                Priced on product version {q.version_no}
              </Typography>
            </Grid>
            <Grid size={{ xs: 12, md: 7 }}>
              <PremiumBreakdownCard breakdown={q.premium_breakdown} />
            </Grid>
          </Grid>
        </CardContent>
      </Collapse>
    </Card>
  );
}

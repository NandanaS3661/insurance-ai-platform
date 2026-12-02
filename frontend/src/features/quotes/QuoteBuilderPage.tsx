// C-05 Premium calculator and eligibility (SDD §8.8). Agents use it in illustrative mode (G-13: no saving).
// The form is generated from the version's rating factors; every change re-prices after a short pause (PR-09).
import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import BookmarkAddIcon from '@mui/icons-material/BookmarkAdd';
import CancelIcon from '@mui/icons-material/Cancel';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import {
  Alert,
  AlertTitle,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Collapse,
  Grid,
  LinearProgress,
  Skeleton,
  Stack,
  Typography,
} from '@mui/material';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useMemo, useRef, useState } from 'react';
import { Link as RouterLink, useParams } from 'react-router-dom';
import { EmptyState } from '../../components/feedback/EmptyState';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { LINE_META } from '../../components/products/lineMeta';
import { PremiumBreakdownCard } from '../../components/products/PremiumBreakdownCard';
import { useDebounced } from '../../hooks/useDebounced';
import { useToast } from '../../hooks/useToast';
import { newIdempotencyKey } from '../../services/http';
import { createQuote, estimatePremium, getProduct } from '../../services/products';
import { getMe } from '../../services/users';
import { describeError, toApiError } from '../../services/errors';
import type { Quote, VersionPublic } from '../../types/products';
import { formatDate, formatMoney } from '../../utils/format';
import { productPaths } from '../products/paths';
import { CoverageSelector, DobField, FactorField } from './QuoteInputs';
import {
  buildPricingInput,
  initialState,
  isDerived,
  serverFieldKey,
  type QuoteFormState,
  type RawValue,
} from './quoteForm';

type Mode = 'client' | 'agent';

export function QuoteBuilderPage({ mode }: { mode: Mode }) {
  const { productId = '' } = useParams();
  const product = useQuery({ queryKey: ['product', productId], queryFn: () => getProduct(productId) });
  const me = useQuery({ queryKey: ['me'], queryFn: getMe, enabled: mode === 'client' });

  if (product.isPending || (mode === 'client' && me.isPending)) {
    return (
      <Grid container spacing={3}>
        <Grid size={{ xs: 12, md: 7 }}>
          <Skeleton variant="rounded" height={480} />
        </Grid>
        <Grid size={{ xs: 12, md: 5 }}>
          <Skeleton variant="rounded" height={320} />
        </Grid>
      </Grid>
    );
  }
  if (product.isError) {
    return toApiError(product.error).status === 404 ? (
      <EmptyState title="Product not available" description="It may have been withdrawn from sale." />
    ) : (
      <ErrorAlert error={product.error} onRetry={() => product.refetch()} />
    );
  }
  const version = product.data.version;
  if (!version) return <EmptyState title="This product has no published version yet" />;
  return (
    <Calculator
      key={version.id}
      mode={mode}
      productId={productId}
      productName={product.data.name}
      line={product.data.line}
      version={version}
      dob={me.data?.profile.date_of_birth ?? null}
    />
  );
}

interface CalculatorProps {
  mode: Mode;
  productId: string;
  productName: string;
  line: keyof typeof LINE_META;
  version: VersionPublic;
  dob: string | null;
}

function Calculator({ mode, productId, productName, line, version, dob }: CalculatorProps) {
  const [state, setState] = useState<QuoteFormState>(() => initialState(version, dob));
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [savedFor, setSavedFor] = useState<{ quote: Quote; input: string } | null>(null);
  // One Idempotency-Key per user intent (SDD §8.4): a changed form is a new intent.
  const intent = useRef<{ input: string | null; key: string } | null>(null);
  const notify = useToast();
  const queryClient = useQueryClient();
  const paths = productPaths(mode);
  const meta = LINE_META[line];

  const built = useMemo(() => buildPricingInput(version, state), [version, state]);
  const inputKey = built.input ? JSON.stringify(built.input) : null;
  const debouncedKey = useDebounced(inputKey, 450);

  const saved = savedFor && savedFor.input === inputKey ? savedFor.quote : null;

  const estimate = useQuery({
    queryKey: ['estimate', productId, debouncedKey],
    queryFn: () => estimatePremium(productId, JSON.parse(debouncedKey as string)),
    enabled: debouncedKey !== null,
    placeholderData: keepPreviousData,
    retry: false,
  });

  const save = useMutation({
    mutationFn: (input: string) => {
      if (intent.current?.input !== input) intent.current = { input, key: newIdempotencyKey() };
      return createQuote(productId, JSON.parse(input), intent.current.key);
    },
    onSuccess: (quote, input) => {
      setSavedFor({ quote, input });
      notify(`Quote ${quote.quote_number} saved`);
      void queryClient.invalidateQueries({ queryKey: ['quotes'] });
    },
  });

  const serverErrors = useMemo(() => {
    const out: Record<string, string> = {};
    if (estimate.isError && toApiError(estimate.error).status === 422) {
      for (const d of toApiError(estimate.error).details) {
        const k = serverFieldKey(d.field, built.input);
        if (k && !out[k]) out[k] = d.issue;
      }
    }
    return out;
  }, [estimate.isError, estimate.error, built.input]);

  const errorFor = (key: string) => (touched[key] ? built.errors[key] : undefined) ?? serverErrors[key];
  const setValue = (key: string, value: RawValue) => {
    setState((s) => ({ ...s, values: { ...s.values, [key]: value } }));
    setTouched((t) => ({ ...t, [key]: true }));
  };
  const setCoverage = (code: string, patch: Partial<{ selected: boolean; amount: number }>) =>
    setState((s) => ({ ...s, coverages: { ...s.coverages, [code]: { ...s.coverages[code], ...patch } } }));

  const result = estimate.data;
  const stale = estimate.isFetching || inputKey !== debouncedKey;
  const inactive = estimate.isError && toApiError(estimate.error).code === 'PRODUCT_INACTIVE';
  const showResult = built.input !== null && result !== undefined;
  const coverageNames = Object.fromEntries(version.coverages.map((c) => [c.code, c.name]));

  return (
    <Stack spacing={3}>
      <Button
        component={RouterLink}
        to={paths.details(productId)}
        startIcon={<ArrowBackIcon />}
        sx={{ alignSelf: 'flex-start' }}
      >
        {productName}
      </Button>
      <Box>
        <Typography variant="h4" component="h1">
          {mode === 'agent' ? 'Illustrate a premium' : 'Calculate your premium'}
        </Typography>
        <Typography color="text.secondary">
          {productName} · Answer a few questions — your price updates as you go.
          {mode === 'agent' && ' Illustrations are not saved and are not an offer.'}
        </Typography>
      </Box>

      {inactive && (
        <Alert severity="warning">
          <AlertTitle>No longer on sale</AlertTitle>
          This product is not available for new quotes.
        </Alert>
      )}

      <Grid container spacing={3} sx={{ alignItems: 'flex-start' }}>
        <Grid size={{ xs: 12, md: 7 }}>
          <Stack spacing={3}>
            <Card>
              <CardContent>
                <SectionTitle step={1} title={mode === 'agent' ? 'About the client' : 'About you'} />
                <Stack spacing={2.5}>
                  {version.rating_factors.map((f) =>
                    isDerived(f) ? (
                      <DobField
                        key={f.key}
                        factor={f}
                        value={state.dob}
                        error={errorFor('dob')}
                        prefilled={Boolean(dob) && state.dob === dob}
                        onChange={(v) => {
                          setState((s) => ({ ...s, dob: v }));
                          setTouched((t) => ({ ...t, dob: true }));
                        }}
                      />
                    ) : (
                      <FactorField
                        key={f.key}
                        factor={f}
                        value={state.values[f.key] ?? ''}
                        error={errorFor(f.key)}
                        onChange={(v) => setValue(f.key, v)}
                      />
                    ),
                  )}
                </Stack>
              </CardContent>
            </Card>

            <Card>
              <CardContent>
                <SectionTitle step={2} title="Choose your cover" />
                <Stack spacing={2}>
                  {version.coverages.map((c) => (
                    <CoverageSelector
                      key={c.code}
                      coverage={c}
                      currency={version.currency}
                      choice={state.coverages[c.code]}
                      error={errorFor(`coverage:${c.code}`)}
                      accent={meta.color}
                      onChange={(patch) => setCoverage(c.code, patch)}
                    />
                  ))}
                </Stack>
              </CardContent>
            </Card>
          </Stack>
        </Grid>

        <Grid size={{ xs: 12, md: 5 }} sx={{ position: { md: 'sticky' }, top: { md: 88 } }}>
          <Card sx={{ overflow: 'hidden', borderTop: 4, borderColor: meta.color }} aria-live="polite">
            <Box sx={{ height: 4 }}>{stale && built.input && <LinearProgress aria-label="Updating price" />}</Box>
            <CardContent>
              <SectionTitle step={3} title={mode === 'agent' ? 'Illustration' : 'Your price'} />
              {!built.input ? (
                <Box sx={{ py: 4, textAlign: 'center', color: 'text.secondary' }}>
                  <Typography>
                    {Object.keys(built.errors).length
                      ? 'Fix the highlighted answers to see a price.'
                      : 'Answer the questions to see your price.'}
                  </Typography>
                </Box>
              ) : estimate.isError && !inactive && toApiError(estimate.error).status !== 422 ? (
                <ErrorAlert error={estimate.error} onRetry={() => estimate.refetch()} />
              ) : !showResult ? (
                <Box sx={{ py: 4, display: 'grid', placeItems: 'center' }}>
                  <CircularProgress aria-label="Calculating" />
                </Box>
              ) : (
                <Box sx={{ opacity: stale ? 0.55 : 1, transition: 'opacity .2s' }}>
                  {result.eligibility.eligible ? (
                    <Chip icon={<CheckCircleIcon />} color="success" label="Eligible" sx={{ mb: 2, fontWeight: 600 }} />
                  ) : (
                    <Alert severity="error" icon={<CancelIcon />} sx={{ mb: 2 }}>
                      <AlertTitle>Not eligible</AlertTitle>
                      <Box component="ul" sx={{ m: 0, pl: 2 }}>
                        {result.eligibility.failures.map((f) => (
                          <li key={f.rule_id}>{f.message}</li>
                        ))}
                      </Box>
                    </Alert>
                  )}
                  {result.premium && <PremiumBreakdownCard breakdown={result.premium} coverageNames={coverageNames} />}
                </Box>
              )}

              {mode === 'client' && (
                <Box sx={{ mt: 3 }}>
                  <Collapse in={saved !== null}>
                    {saved && (
                      <Alert severity="success" sx={{ mb: 2 }}>
                        <AlertTitle>Quote {saved.quote_number} saved</AlertTitle>
                        {formatMoney(saved.total_premium, saved.currency)} · valid until {formatDate(saved.valid_until)}
                        . <RouterLink to="/client/quotes">View my quotes</RouterLink>
                      </Alert>
                    )}
                  </Collapse>
                  {save.isError && (
                    <Alert severity="error" sx={{ mb: 2 }}>
                      {describeError(save.error)}
                    </Alert>
                  )}
                  <Button
                    fullWidth
                    size="large"
                    variant="contained"
                    startIcon={save.isPending ? <CircularProgress size={18} color="inherit" /> : <BookmarkAddIcon />}
                    disabled={!result?.eligibility.eligible || stale || save.isPending || saved !== null || inactive}
                    onClick={() => inputKey && save.mutate(inputKey)}
                  >
                    {saved ? 'Saved' : 'Save this quote'}
                  </Button>
                  <Typography
                    variant="caption"
                    color="text.secondary"
                    sx={{ display: 'block', mt: 1, textAlign: 'center' }}
                  >
                    Saved quotes hold this price for {version.quote_validity_days} days.
                  </Typography>
                </Box>
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </Stack>
  );
}

function SectionTitle({ step, title }: { step: number; title: string }) {
  return (
    <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 2.5 }}>
      <Box
        aria-hidden
        sx={{
          width: 28,
          height: 28,
          borderRadius: '50%',
          bgcolor: 'primary.main',
          color: 'primary.contrastText',
          display: 'grid',
          placeItems: 'center',
          fontWeight: 700,
          fontSize: 14,
        }}
      >
        {step}
      </Box>
      <Typography variant="h6" component="h2">
        {title}
      </Typography>
    </Stack>
  );
}

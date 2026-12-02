// P-02 / C-04 Product details (SDD §8.8): coverage table, required documents, terms, quote call to action.
import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import CalculateIcon from '@mui/icons-material/Calculate';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import DescriptionIcon from '@mui/icons-material/Description';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Grid,
  List,
  ListItem,
  ListItemIcon,
  ListItemText,
  Skeleton,
  Stack,
  Typography,
} from '@mui/material';
import { useQuery } from '@tanstack/react-query';
import { Link as RouterLink, useParams } from 'react-router-dom';
import { EmptyState } from '../../components/feedback/EmptyState';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { LINE_META } from '../../components/products/lineMeta';
import { getProduct } from '../../services/products';
import { toApiError } from '../../services/errors';
import { formatCompactMoney, formatMoney, humanize } from '../../utils/format';
import { productPaths, type CatalogueMode } from './paths';

export function ProductDetailsPage({ mode }: { mode: CatalogueMode }) {
  const { productId = '' } = useParams();
  const paths = productPaths(mode);
  const product = useQuery({ queryKey: ['product', productId], queryFn: () => getProduct(productId) });

  if (product.isPending) return <Skeleton variant="rounded" height={420} />;
  if (product.isError) {
    return toApiError(product.error).status === 404 ? (
      <EmptyState
        title="Product not available"
        description="It may have been withdrawn from sale."
        action={
          <Button component={RouterLink} to={paths.list}>
            Back to products
          </Button>
        }
      />
    ) : (
      <ErrorAlert error={product.error} onRetry={() => product.refetch()} />
    );
  }

  const p = product.data;
  const v = p.version;
  const meta = LINE_META[p.line];
  const quoteLabel =
    mode === 'agent' ? 'Illustrate premium' : mode === 'public' ? 'Log in to get a quote' : 'Calculate my premium';

  return (
    <Stack spacing={3}>
      <Button component={RouterLink} to={paths.list} startIcon={<ArrowBackIcon />} sx={{ alignSelf: 'flex-start' }}>
        All products
      </Button>
      <Box
        sx={{
          background: meta.gradient,
          color: 'common.white',
          borderRadius: 3,
          p: { xs: 3, md: 4 },
          position: 'relative',
          overflow: 'hidden',
        }}
      >
        <Box aria-hidden sx={{ position: 'absolute', right: 24, top: 8, opacity: 0.15, '& svg': { fontSize: 180 } }}>
          {meta.icon}
        </Box>
        <Chip
          label={meta.label}
          size="small"
          sx={{ bgcolor: 'rgba(255,255,255,.22)', color: 'inherit', fontWeight: 600 }}
        />
        <Typography variant="h3" component="h1" sx={{ fontWeight: 800, mt: 1, position: 'relative' }}>
          {p.name}
        </Typography>
        <Typography sx={{ maxWidth: 640, mt: 1, opacity: 0.92, position: 'relative' }}>
          {p.short_description}
        </Typography>
        <Stack direction="row" spacing={1.5} sx={{ mt: 3, flexWrap: 'wrap', rowGap: 1, position: 'relative' }}>
          {v?.term_months && <Chip label={`${v.term_months}-month term`} sx={{ bgcolor: 'rgba(255,255,255,.95)' }} />}
          {v?.renewal_window_days != null && (
            <Chip label={`Renew up to ${v.renewal_window_days} days early`} sx={{ bgcolor: 'rgba(255,255,255,.95)' }} />
          )}
          {v && <Chip label={`Quotes valid ${v.quote_validity_days} days`} sx={{ bgcolor: 'rgba(255,255,255,.95)' }} />}
        </Stack>
        <Button
          component={RouterLink}
          to={paths.quote(p.id)}
          variant="contained"
          size="large"
          startIcon={<CalculateIcon />}
          sx={{
            mt: 3,
            bgcolor: 'common.white',
            color: meta.color,
            '&:hover': { bgcolor: 'grey.100' },
            position: 'relative',
          }}
        >
          {quoteLabel}
        </Button>
      </Box>

      {v && (
        <Grid container spacing={3}>
          <Grid size={{ xs: 12, md: 8 }}>
            <Typography variant="h5" component="h2" sx={{ mb: 2 }}>
              What's covered
            </Typography>
            <Stack spacing={2}>
              {v.coverages.map((c) => (
                <Card key={c.id} variant="outlined">
                  <CardContent>
                    <Stack direction="row" spacing={1} sx={{ alignItems: 'center', justifyContent: 'space-between' }}>
                      <Typography variant="h6" component="h3">
                        {c.name}
                      </Typography>
                      <Chip
                        size="small"
                        color={c.is_mandatory ? 'primary' : 'default'}
                        label={c.is_mandatory ? 'Included' : 'Optional'}
                      />
                    </Stack>
                    <Typography color="text.secondary" sx={{ mt: 0.5 }}>
                      {c.description}
                    </Typography>
                    <Stack direction="row" spacing={3} sx={{ mt: 2, flexWrap: 'wrap', rowGap: 1 }}>
                      <Fact
                        label="Sum insured"
                        value={`${formatCompactMoney(c.sum_insured_min, v.currency)} – ${formatCompactMoney(c.sum_insured_max, v.currency)}`}
                      />
                      <Fact label="In steps of" value={formatCompactMoney(c.sum_insured_step, v.currency)} />
                      <Fact
                        label="Deductible"
                        value={c.deductible_amount ? formatMoney(c.deductible_amount, v.currency, 0) : 'None'}
                      />
                      <Fact
                        label="Waiting period"
                        value={c.waiting_period_days ? `${c.waiting_period_days} days` : 'None'}
                      />
                    </Stack>
                    {c.exclusions_text && (
                      <Typography variant="body2" color="text.secondary" sx={{ mt: 2 }}>
                        <strong>Not covered:</strong> {c.exclusions_text}
                      </Typography>
                    )}
                  </CardContent>
                </Card>
              ))}
            </Stack>
            {(v.description || v.terms_text) && (
              <Accordion sx={{ mt: 3 }} disableGutters>
                <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                  <Typography sx={{ fontWeight: 600 }}>Policy terms</Typography>
                </AccordionSummary>
                <AccordionDetails>
                  {v.description && <Typography sx={{ mb: 1 }}>{v.description}</Typography>}
                  {v.terms_text && (
                    <Typography variant="body2" color="text.secondary" sx={{ whiteSpace: 'pre-line' }}>
                      {v.terms_text}
                    </Typography>
                  )}
                </AccordionDetails>
              </Accordion>
            )}
          </Grid>
          <Grid size={{ xs: 12, md: 4 }}>
            <Card variant="outlined" sx={{ position: { md: 'sticky' }, top: { md: 88 } }}>
              <CardContent>
                <Typography variant="h6" component="h2">
                  Documents you'll need
                </Typography>
                <List dense>
                  {v.required_documents.map((d) => (
                    <ListItem key={d.document_type} disableGutters>
                      <ListItemIcon sx={{ minWidth: 36 }}>
                        <DescriptionIcon color="action" />
                      </ListItemIcon>
                      <ListItemText
                        primary={`${humanize(d.document_type)}${d.is_mandatory ? '' : ' (optional)'}`}
                        secondary={d.description}
                      />
                    </ListItem>
                  ))}
                  {v.required_documents.length === 0 && <ListItem disableGutters>No documents required.</ListItem>}
                </List>
                <Typography variant="h6" component="h2" sx={{ mt: 1 }}>
                  We'll ask about
                </Typography>
                <List dense>
                  {v.rating_factors.map((f) => (
                    <ListItem key={f.key} disableGutters>
                      <ListItemIcon sx={{ minWidth: 36 }}>
                        <CheckCircleIcon color="success" fontSize="small" />
                      </ListItemIcon>
                      <ListItemText primary={f.derived_from ? 'Your date of birth' : f.label} />
                    </ListItem>
                  ))}
                </List>
              </CardContent>
            </Card>
          </Grid>
        </Grid>
      )}
    </Stack>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <Box>
      <Typography variant="caption" color="text.secondary">
        {label}
      </Typography>
      <Typography sx={{ fontWeight: 600 }}>{value}</Typography>
    </Box>
  );
}

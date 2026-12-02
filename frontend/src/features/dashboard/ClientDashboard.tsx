// C-02 Client dashboard (SDD §8.8). Application/policy/claim cards arrive with those services (Phase 3.4-3.5).
import AssignmentIcon from '@mui/icons-material/Assignment';
import CalculateIcon from '@mui/icons-material/Calculate';
import GppGoodIcon from '@mui/icons-material/GppGood';
import ReceiptLongIcon from '@mui/icons-material/ReceiptLong';
import ShieldIcon from '@mui/icons-material/Shield';
import StorefrontIcon from '@mui/icons-material/Storefront';
import {
  Button,
  Card,
  CardContent,
  Grid,
  List,
  ListItemButton,
  ListItemText,
  Skeleton,
  Stack,
  Typography,
} from '@mui/material';
import { useQuery } from '@tanstack/react-query';
import { Link as RouterLink } from 'react-router-dom';
import { StatCard } from '../../components/data/StatCard';
import { StatusChip } from '../../components/data/StatusChip';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { ProductCard } from '../../components/products/ProductCard';
import { useAuth } from '../../hooks/useAuth';
import { listProducts, listQuotes } from '../../services/products';
import { formatMoney, relativeDays } from '../../utils/format';
import { useProductNames } from '../quotes/useProductNames';
import { ComingSoonCard } from './ComingSoonCard';
import { Greeting } from './Greeting';

export function ClientDashboard() {
  const { user } = useAuth();
  const products = useQuery({ queryKey: ['products', 'featured'], queryFn: () => listProducts({ page_size: 3 }) });
  const valid = useQuery({
    queryKey: ['quotes', 'ISSUED', 'dash'],
    queryFn: () => listQuotes({ effective_status: 'ISSUED', page_size: 5 }),
  });
  const all = useQuery({ queryKey: ['quotes', '', 'dash'], queryFn: () => listQuotes({ page_size: 1 }) });
  const names = useProductNames();

  return (
    <>
      <Greeting
        name={user?.full_name ?? ''}
        subtitle="Find cover that fits, and keep track of everything in one place."
      >
        <Stack direction="row" spacing={1.5} sx={{ flexWrap: 'wrap', rowGap: 1 }}>
          <Button
            variant="contained"
            component={RouterLink}
            to="/client/products"
            startIcon={<CalculateIcon />}
            sx={{ bgcolor: 'common.white', color: 'primary.main', '&:hover': { bgcolor: 'grey.100' } }}
          >
            Get a quote
          </Button>
          <Button
            variant="outlined"
            component={RouterLink}
            to="/client/quotes"
            sx={{ color: 'common.white', borderColor: 'rgba(255,255,255,.6)' }}
          >
            My quotes
          </Button>
        </Stack>
      </Greeting>

      <Grid container spacing={3} sx={{ mb: 3 }}>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <StatCard label="Valid quotes" value={valid.data?.total} icon={<ReceiptLongIcon />} to="/client/quotes" />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <StatCard
            label="Quotes saved"
            value={all.data?.total}
            icon={<CalculateIcon />}
            accent="secondary.main"
            to="/client/quotes"
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <StatCard
            label="Products available"
            value={products.data?.total}
            icon={<StorefrontIcon />}
            accent="#7c3aed"
            to="/client/products"
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <ComingSoonCard
            icon={<GppGoodIcon />}
            title="Policies"
            text="Your policies will appear here once applications open."
          />
        </Grid>
      </Grid>

      <Grid container spacing={3}>
        <Grid size={{ xs: 12, md: 5 }}>
          <Card sx={{ height: '100%' }}>
            <CardContent>
              <Typography variant="h6" component="h2">
                Quotes you can still use
              </Typography>
              {valid.isError && <ErrorAlert error={valid.error} onRetry={() => valid.refetch()} />}
              {valid.isPending ? (
                <Skeleton variant="rounded" height={160} sx={{ mt: 2 }} />
              ) : valid.data && valid.data.items.length > 0 ? (
                <List>
                  {valid.data.items.map((q) => (
                    <ListItemButton key={q.id} component={RouterLink} to="/client/quotes" sx={{ borderRadius: 1 }}>
                      <ListItemText
                        primary={`${names[q.product_id] ?? 'Insurance product'} · ${formatMoney(q.total_premium, q.currency)}`}
                        secondary={`${q.quote_number} · expires ${relativeDays(q.valid_until)}`}
                      />
                      <StatusChip status={q.effective_status} />
                    </ListItemButton>
                  ))}
                </List>
              ) : (
                <Stack spacing={2} sx={{ alignItems: 'flex-start', mt: 2 }}>
                  <Typography color="text.secondary">
                    Start by exploring products and saving a price you like.
                  </Typography>
                  <Button component={RouterLink} to="/client/products" variant="outlined">
                    Explore products
                  </Button>
                </Stack>
              )}
            </CardContent>
          </Card>
        </Grid>
        <Grid size={{ xs: 12, md: 7 }}>
          <Stack spacing={3} sx={{ height: '100%' }}>
            <Grid container spacing={2}>
              <Grid size={{ xs: 12, sm: 6 }}>
                <ComingSoonCard
                  icon={<AssignmentIcon />}
                  title="Applications"
                  text="Apply online with a saved quote — coming in the next release."
                />
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <ComingSoonCard
                  icon={<ShieldIcon />}
                  title="Claims"
                  text="Submit and track claims on your policies — coming soon."
                />
              </Grid>
            </Grid>
            <Typography variant="h6" component="h2">
              Popular products
            </Typography>
            <Grid container spacing={2}>
              {products.data?.items.slice(0, 2).map((p) => (
                <Grid key={p.id} size={{ xs: 12, sm: 6 }}>
                  <ProductCard
                    product={p}
                    detailsTo={`/client/products/${p.id}`}
                    quoteTo={`/client/products/${p.id}/quote`}
                  />
                </Grid>
              ))}
              {products.isPending && <Skeleton variant="rounded" height={240} sx={{ width: '100%' }} />}
            </Grid>
          </Stack>
        </Grid>
      </Grid>
    </>
  );
}

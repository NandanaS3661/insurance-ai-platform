// G-01 Agent dashboard (SDD §8.8). Assignment and review cards arrive with the Agent/Application services.
import AssignmentIndIcon from '@mui/icons-material/AssignmentInd';
import CalculateIcon from '@mui/icons-material/Calculate';
import PeopleIcon from '@mui/icons-material/People';
import RateReviewIcon from '@mui/icons-material/RateReview';
import StorefrontIcon from '@mui/icons-material/Storefront';
import { Button, Grid, Stack, Typography } from '@mui/material';
import { useQuery } from '@tanstack/react-query';
import { Link as RouterLink } from 'react-router-dom';
import { StatCard } from '../../components/data/StatCard';
import { ProductCard } from '../../components/products/ProductCard';
import { useAuth } from '../../hooks/useAuth';
import { listProducts } from '../../services/products';
import { ComingSoonCard } from './ComingSoonCard';
import { Greeting } from './Greeting';

export function AgentDashboard() {
  const { user } = useAuth();
  const products = useQuery({ queryKey: ['products', 'agent-dash'], queryFn: () => listProducts({ page_size: 6 }) });
  return (
    <>
      <Greeting name={user?.full_name ?? ''} subtitle="Your clients, applications and products at a glance.">
        <Button
          variant="contained"
          component={RouterLink}
          to="/agent/products"
          startIcon={<CalculateIcon />}
          sx={{ bgcolor: 'common.white', color: 'primary.main', '&:hover': { bgcolor: 'grey.100' } }}
        >
          Illustrate a premium
        </Button>
      </Greeting>
      <Grid container spacing={3} sx={{ mb: 3 }}>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <StatCard
            label="Products on sale"
            value={products.data?.total}
            icon={<StorefrontIcon />}
            to="/agent/products"
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <ComingSoonCard
            icon={<AssignmentIndIcon />}
            title="Active assignments"
            text="Clients and applications assigned to you will show here."
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <ComingSoonCard
            icon={<RateReviewIcon />}
            title="Under review"
            text="Applications waiting for your recommendation."
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <ComingSoonCard icon={<PeopleIcon />} title="Capacity" text="Your workload against your capacity." />
        </Grid>
      </Grid>
      <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
        <Typography variant="h6" component="h2">
          Products you can offer
        </Typography>
        <Button component={RouterLink} to="/agent/products">
          View all
        </Button>
      </Stack>
      <Grid container spacing={3}>
        {products.data?.items.slice(0, 3).map((p) => (
          <Grid key={p.id} size={{ xs: 12, sm: 6, lg: 4 }}>
            <ProductCard
              product={p}
              detailsTo={`/agent/products/${p.id}`}
              quoteTo={`/agent/products/${p.id}/quote`}
              quoteLabel="Illustrate premium"
            />
          </Grid>
        ))}
      </Grid>
    </>
  );
}

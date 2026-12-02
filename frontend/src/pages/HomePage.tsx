// Home (SDD §8.3): links to products, login. Shows the live catalogue.
import BoltIcon from '@mui/icons-material/Bolt';
import SavingsIcon from '@mui/icons-material/Savings';
import VerifiedUserIcon from '@mui/icons-material/VerifiedUser';
import { Box, Button, Card, CardContent, Grid, Skeleton, Stack, Typography } from '@mui/material';
import { useQuery } from '@tanstack/react-query';
import { Link as RouterLink } from 'react-router-dom';
import { ProductCard } from '../components/products/ProductCard';
import { useAuth } from '../hooks/useAuth';
import { ROLE_HOME } from '../routes/paths';
import { listProducts } from '../services/products';

const STEPS = [
  {
    icon: <BoltIcon />,
    title: 'See your price instantly',
    text: 'Answer a few questions and watch your premium update as you go.',
  },
  {
    icon: <SavingsIcon />,
    title: 'Save quotes',
    text: 'Hold a price while you decide. Every rule behind it is shown.',
  },
  {
    icon: <VerifiedUserIcon />,
    title: 'Apply with support',
    text: 'An agent helps with your application, documents and claims.',
  },
];

export function HomePage() {
  const { user } = useAuth();
  const products = useQuery({ queryKey: ['products', 'home'], queryFn: () => listProducts({ page_size: 3 }) });
  return (
    <Stack spacing={6}>
      <Box
        sx={{
          background: 'linear-gradient(120deg, #0b4f8a 0%, #0f766e 100%)',
          color: 'common.white',
          borderRadius: 4,
          p: { xs: 4, md: 7 },
          position: 'relative',
          overflow: 'hidden',
        }}
      >
        <Box
          aria-hidden
          sx={{
            position: 'absolute',
            width: 420,
            height: 420,
            borderRadius: '50%',
            right: -120,
            top: -160,
            bgcolor: 'rgba(255,255,255,.08)',
          }}
        />
        <Box
          aria-hidden
          sx={{
            position: 'absolute',
            width: 260,
            height: 260,
            borderRadius: '50%',
            right: 80,
            bottom: -160,
            bgcolor: 'rgba(255,255,255,.06)',
          }}
        />
        <Typography variant="h3" component="h1" sx={{ fontWeight: 800, maxWidth: 640, position: 'relative' }}>
          Insurance, explained and managed in one place
        </Typography>
        <Typography sx={{ mt: 2, maxWidth: 560, opacity: 0.9, fontSize: 18, position: 'relative' }}>
          Compare cover, get a transparent price in seconds, and track everything from application to claim.
        </Typography>
        <Stack direction="row" spacing={2} sx={{ mt: 4, position: 'relative', flexWrap: 'wrap', rowGap: 1.5 }}>
          <Button
            size="large"
            variant="contained"
            component={RouterLink}
            to={user ? `${ROLE_HOME[user.role]}${user.role === 'ADMIN' ? '' : '/products'}` : '/products'}
            sx={{ bgcolor: 'common.white', color: 'primary.main', '&:hover': { bgcolor: 'grey.100' } }}
          >
            {user ? 'Go to my dashboard' : 'Explore products'}
          </Button>
          {!user && (
            <Button
              size="large"
              variant="outlined"
              component={RouterLink}
              to="/login"
              sx={{ color: 'common.white', borderColor: 'rgba(255,255,255,.6)' }}
            >
              Log in
            </Button>
          )}
        </Stack>
      </Box>

      <Grid container spacing={3}>
        {STEPS.map((s) => (
          <Grid key={s.title} size={{ xs: 12, md: 4 }}>
            <Card variant="outlined" sx={{ height: '100%' }}>
              <CardContent>
                <Box sx={{ color: 'primary.main', '& svg': { fontSize: 36 } }}>{s.icon}</Box>
                <Typography variant="h6" sx={{ mt: 1 }}>
                  {s.title}
                </Typography>
                <Typography color="text.secondary">{s.text}</Typography>
              </CardContent>
            </Card>
          </Grid>
        ))}
      </Grid>

      <Box>
        <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
          <Typography variant="h5" component="h2">
            Products
          </Typography>
          <Button component={RouterLink} to="/products">
            See all
          </Button>
        </Stack>
        <Grid container spacing={3}>
          {products.isPending &&
            [0, 1, 2].map((i) => (
              <Grid key={i} size={{ xs: 12, sm: 6, lg: 4 }}>
                <Skeleton variant="rounded" height={280} />
              </Grid>
            ))}
          {products.data?.items.map((p) => (
            <Grid key={p.id} size={{ xs: 12, sm: 6, lg: 4 }}>
              <ProductCard
                product={p}
                detailsTo={`/products/${p.id}`}
                quoteTo={
                  user?.role === 'CLIENT'
                    ? `/client/products/${p.id}/quote`
                    : `/login?next=${encodeURIComponent(`/client/products/${p.id}/quote`)}`
                }
                quoteLabel={user?.role === 'CLIENT' ? 'Get a quote' : 'Log in to quote'}
              />
            </Grid>
          ))}
        </Grid>
      </Box>
    </Stack>
  );
}

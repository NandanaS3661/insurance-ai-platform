// P-01 / C-03 / G-13 Product listing (SDD §8.8): line filter, debounced search, product cards.
import SearchIcon from '@mui/icons-material/Search';
import {
  Grid,
  InputAdornment,
  Pagination,
  Skeleton,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
} from '@mui/material';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { PageHeader } from '../../components/data/PageHeader';
import { EmptyState } from '../../components/feedback/EmptyState';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { LINE_META } from '../../components/products/lineMeta';
import { ProductCard } from '../../components/products/ProductCard';
import { useDebounced } from '../../hooks/useDebounced';
import { listProducts } from '../../services/products';
import type { ProductLine } from '../../types/products';
import { productPaths, type CatalogueMode } from './paths';

const PAGE_SIZE = 12;

export function ProductCataloguePage({ mode }: { mode: CatalogueMode }) {
  const [line, setLine] = useState<ProductLine | ''>('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const q = useDebounced(search.trim(), 400);
  const query = q.length >= 2 ? q : '';
  const paths = productPaths(mode);

  const products = useQuery({
    queryKey: ['products', 'catalogue', line, query, page],
    queryFn: () => listProducts({ line, q: query, page, page_size: PAGE_SIZE, status: '' }),
    placeholderData: keepPreviousData,
  });

  const quoteLabel = mode === 'agent' ? 'Illustrate premium' : mode === 'public' ? 'Log in to quote' : 'Get a quote';
  const pages = products.data ? Math.max(1, Math.ceil(products.data.total / PAGE_SIZE)) : 1;

  return (
    <>
      <PageHeader
        title={mode === 'agent' ? 'Product catalogue' : 'Insurance products'}
        subtitle={
          mode === 'agent'
            ? 'Explain cover and illustrate premiums for your clients.'
            : 'Compare cover, then see your price instantly.'
        }
      />
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} sx={{ mb: 3 }}>
        <TextField
          placeholder="Search by name or code"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          slotProps={{
            input: {
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon />
                </InputAdornment>
              ),
            },
            htmlInput: { 'aria-label': 'Search products' },
          }}
          helperText={search.trim().length === 1 ? 'Type at least 2 characters' : ' '}
          sx={{ maxWidth: { md: 380 } }}
        />
        <ToggleButtonGroup
          exclusive
          value={line}
          onChange={(_, v: ProductLine | '' | null) => {
            setLine(v ?? '');
            setPage(1);
          }}
          aria-label="Filter by line of business"
          size="small"
          sx={{ alignSelf: { md: 'flex-start' }, flexWrap: 'wrap' }}
        >
          <ToggleButton value="">All</ToggleButton>
          {(Object.keys(LINE_META) as ProductLine[]).map((l) => (
            <ToggleButton key={l} value={l} sx={{ gap: 0.75 }}>
              {LINE_META[l].icon}
              {LINE_META[l].label}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
      </Stack>

      {products.isError && <ErrorAlert error={products.error} onRetry={() => products.refetch()} />}

      {products.isPending ? (
        <Grid container spacing={3}>
          {[0, 1, 2].map((i) => (
            <Grid key={i} size={{ xs: 12, sm: 6, lg: 4 }}>
              <Skeleton variant="rounded" height={300} />
            </Grid>
          ))}
        </Grid>
      ) : products.data && products.data.items.length === 0 ? (
        <EmptyState
          title={query || line ? 'No products match' : 'No products available'}
          description={query || line ? 'Try another search or line of business.' : 'Please check back later.'}
        />
      ) : (
        <Grid container spacing={3} sx={{ opacity: products.isPlaceholderData ? 0.6 : 1, transition: 'opacity .2s' }}>
          {products.data?.items.map((p) => (
            <Grid key={p.id} size={{ xs: 12, sm: 6, lg: 4 }}>
              <ProductCard
                product={p}
                detailsTo={paths.details(p.id)}
                quoteTo={paths.quote(p.id)}
                quoteLabel={quoteLabel}
              />
            </Grid>
          ))}
        </Grid>
      )}
      {pages > 1 && (
        <Stack sx={{ alignItems: 'center', mt: 4 }}>
          <Pagination count={pages} page={page} onChange={(_, p) => setPage(p)} color="primary" />
        </Stack>
      )}
    </>
  );
}

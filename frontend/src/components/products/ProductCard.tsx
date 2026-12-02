import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import CalculateIcon from '@mui/icons-material/Calculate';
import { Box, Button, Card, CardActions, CardContent, Chip, Stack, Typography } from '@mui/material';
import { Link as RouterLink } from 'react-router-dom';
import type { ProductSummary } from '../../types/products';
import { StatusChip } from '../data/StatusChip';
import { LINE_META } from './lineMeta';

interface Props {
  product: ProductSummary;
  detailsTo: string;
  quoteTo?: string;
  quoteLabel?: string;
}

export function ProductCard({ product, detailsTo, quoteTo, quoteLabel = 'Get a quote' }: Props) {
  const meta = LINE_META[product.line];
  const v = product.current_version;
  return (
    <Card
      sx={{
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        transition: 'transform .2s ease, box-shadow .2s ease',
        '&:hover': { transform: 'translateY(-4px)', boxShadow: 6 },
      }}
    >
      <Box sx={{ background: meta.gradient, color: 'common.white', p: 2.5, position: 'relative', overflow: 'hidden' }}>
        <Box aria-hidden sx={{ position: 'absolute', right: -16, top: -16, opacity: 0.18, '& svg': { fontSize: 120 } }}>
          {meta.icon}
        </Box>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1 }}>
          <Chip
            label={meta.label}
            size="small"
            sx={{ bgcolor: 'rgba(255,255,255,.22)', color: 'inherit', fontWeight: 600 }}
          />
          {product.status !== 'ACTIVE' && <StatusChip status={product.status} />}
        </Stack>
        <Typography variant="h6" component="h2" sx={{ fontWeight: 700, position: 'relative' }}>
          {product.name}
        </Typography>
        <Typography variant="caption" sx={{ opacity: 0.85 }}>
          {product.code}
        </Typography>
      </Box>
      <CardContent sx={{ flexGrow: 1 }}>
        <Typography color="text.secondary">{product.short_description}</Typography>
        {v && (
          <Stack direction="row" spacing={1} sx={{ mt: 2, flexWrap: 'wrap', rowGap: 1 }}>
            {v.term_months && <Chip size="small" variant="outlined" label={`${v.term_months}-month term`} />}
            <Chip size="small" variant="outlined" label={v.currency} />
            <Chip size="small" variant="outlined" label={`Version ${v.version_no}`} />
          </Stack>
        )}
      </CardContent>
      <CardActions sx={{ px: 2, pb: 2, gap: 1 }}>
        <Button component={RouterLink} to={detailsTo} endIcon={<ArrowForwardIcon />}>
          Details
        </Button>
        {quoteTo && (
          <Button component={RouterLink} to={quoteTo} variant="contained" startIcon={<CalculateIcon />}>
            {quoteLabel}
          </Button>
        )}
      </CardActions>
    </Card>
  );
}

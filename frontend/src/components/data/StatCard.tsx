// Dashboard metric (SDD §8.5 StatCard): animated number, optional link and trend sparkline.
import { Box, Card, CardActionArea, CardContent, Skeleton, Stack, Typography } from '@mui/material';
import type { ReactNode } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { useCountUp } from '../../hooks/useCountUp';
import { formatNumber } from '../../utils/format';

interface Props {
  label: string;
  value: number | undefined;
  icon?: ReactNode;
  to?: string;
  hint?: ReactNode;
  accent?: string;
  format?: (n: number) => string;
}

export function StatCard({ label, value, icon, to, hint, accent = 'primary.main', format = formatNumber }: Props) {
  const animated = useCountUp(value ?? 0);
  const body = (
    <CardContent>
      <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
        {icon && (
          <Box
            sx={{
              width: 48,
              height: 48,
              borderRadius: 2,
              display: 'grid',
              placeItems: 'center',
              color: accent,
              bgcolor: 'action.hover',
              flexShrink: 0,
            }}
            aria-hidden
          >
            {icon}
          </Box>
        )}
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="body2" color="text.secondary" noWrap>
            {label}
          </Typography>
          {value === undefined ? (
            <Skeleton width={60} height={40} />
          ) : (
            <Typography variant="h4" component="p" sx={{ fontWeight: 700, lineHeight: 1.2 }}>
              {format(Math.round(animated))}
            </Typography>
          )}
          {hint && (
            <Typography variant="caption" color="text.secondary">
              {hint}
            </Typography>
          )}
        </Box>
      </Stack>
    </CardContent>
  );
  return (
    <Card
      sx={{
        height: '100%',
        borderTop: 3,
        borderColor: accent,
        transition: 'transform .15s, box-shadow .15s',
        '&:hover': to ? { transform: 'translateY(-2px)', boxShadow: 4 } : undefined,
      }}
    >
      {to ? (
        <CardActionArea component={RouterLink} to={to} sx={{ height: '100%' }}>
          {body}
        </CardActionArea>
      ) : (
        body
      )}
    </Card>
  );
}

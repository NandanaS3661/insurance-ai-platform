// Small accessible bar chart (SDD §8.5 SimpleChart): SVG, hover tooltip, data table for screen readers.
import { Box, Tooltip, Typography } from '@mui/material';
import { useMemo } from 'react';

export interface BarDatum {
  label: string;
  value: number;
  title?: string;
}

export function BarChart({ data, height = 140, title }: { data: BarDatum[]; height?: number; title: string }) {
  const max = useMemo(() => Math.max(1, ...data.map((d) => d.value)), [data]);
  if (data.length === 0) {
    return (
      <Box sx={{ height, display: 'grid', placeItems: 'center', color: 'text.secondary' }}>
        <Typography variant="body2">No data yet</Typography>
      </Box>
    );
  }
  return (
    <Box>
      <Box
        role="img"
        aria-label={`${title}: ${data.map((d) => `${d.label} ${d.value}`).join(', ')}`}
        sx={{ display: 'flex', alignItems: 'flex-end', gap: 0.5, height, px: 0.5 }}
      >
        {data.map((d) => (
          <Tooltip key={d.label} title={d.title ?? `${d.label}: ${d.value}`} placement="top" arrow>
            <Box
              sx={{
                flex: 1,
                minWidth: 4,
                height: `${Math.max(3, (d.value / max) * 100)}%`,
                bgcolor: d.value ? 'primary.main' : 'action.disabledBackground',
                borderRadius: '4px 4px 0 0',
                transition: 'height .4s ease, opacity .15s',
                '&:hover': { opacity: 0.75 },
              }}
            />
          </Tooltip>
        ))}
      </Box>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', mt: 0.5 }}>
        <Typography variant="caption" color="text.secondary">
          {data[0].label}
        </Typography>
        <Typography variant="caption" color="text.secondary">
          {data[data.length - 1].label}
        </Typography>
      </Box>
    </Box>
  );
}

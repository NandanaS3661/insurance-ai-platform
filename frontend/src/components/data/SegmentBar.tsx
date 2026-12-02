// Proportional breakdown bar with a legend (e.g. users by role, products by status).
import { Box, Stack, Typography } from '@mui/material';

export interface Segment {
  label: string;
  value: number;
  color: string;
}

export function SegmentBar({ segments, label }: { segments: Segment[]; label: string }) {
  const total = segments.reduce((s, x) => s + x.value, 0);
  return (
    <Box>
      <Box
        role="img"
        aria-label={`${label}: ${segments.map((s) => `${s.label} ${s.value}`).join(', ')}`}
        sx={{ display: 'flex', height: 12, borderRadius: 6, overflow: 'hidden', bgcolor: 'action.hover' }}
      >
        {total > 0 &&
          segments.map((s) => (
            <Box
              key={s.label}
              sx={{ width: `${(s.value / total) * 100}%`, bgcolor: s.color, transition: 'width .5s ease' }}
            />
          ))}
      </Box>
      <Stack direction="row" spacing={2} sx={{ mt: 1, flexWrap: 'wrap', rowGap: 0.5 }}>
        {segments.map((s) => (
          <Stack key={s.label} direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
            <Box sx={{ width: 10, height: 10, borderRadius: '50%', bgcolor: s.color }} aria-hidden />
            <Typography variant="body2">
              {s.label} <strong>{s.value}</strong>
            </Typography>
          </Stack>
        ))}
      </Stack>
    </Box>
  );
}

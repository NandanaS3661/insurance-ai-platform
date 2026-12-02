import { Box, Typography } from '@mui/material';
import type { ReactNode } from 'react';

function partOfDay(d = new Date()): string {
  const h = Number(
    new Intl.DateTimeFormat('en-IN', { hour: 'numeric', hour12: false, timeZone: 'Asia/Kolkata' }).format(d),
  );
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
}

/** Gradient welcome banner used on the role dashboards. */
export function Greeting({ name, subtitle, children }: { name: string; subtitle: string; children?: ReactNode }) {
  const first = name.split(' ')[0];
  return (
    <Box
      sx={{
        background: 'linear-gradient(120deg, #0b4f8a 0%, #0f766e 100%)',
        color: 'common.white',
        borderRadius: 3,
        p: { xs: 3, md: 4 },
        mb: 3,
        position: 'relative',
        overflow: 'hidden',
      }}
    >
      <Box
        aria-hidden
        sx={{
          position: 'absolute',
          width: 320,
          height: 320,
          borderRadius: '50%',
          right: -80,
          top: -140,
          background: 'rgba(255,255,255,.08)',
        }}
      />
      <Typography variant="h4" component="h1" sx={{ fontWeight: 800, position: 'relative' }}>
        {partOfDay()}, {first}
      </Typography>
      <Typography sx={{ opacity: 0.9, mt: 0.5, position: 'relative' }}>{subtitle}</Typography>
      {children && <Box sx={{ mt: 2.5, position: 'relative' }}>{children}</Box>}
    </Box>
  );
}

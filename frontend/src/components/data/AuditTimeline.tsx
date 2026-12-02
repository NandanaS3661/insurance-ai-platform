// AuditTable (SDD §8.5) in timeline form: who did what, when, with the metadata on demand.
import { Box, Chip, Collapse, Stack, Typography } from '@mui/material';
import { useState } from 'react';
import type { AuditEvent } from '../../types/users';
import { formatDateTime, humanize } from '../../utils/format';

export function AuditTimeline({ events }: { events: AuditEvent[] }) {
  const [open, setOpen] = useState<string | null>(null);
  if (events.length === 0) return <Typography color="text.secondary">No activity recorded.</Typography>;
  return (
    <Box component="ol" sx={{ listStyle: 'none', m: 0, p: 0 }}>
      {events.map((e, i) => {
        const hasMeta = e.metadata && Object.keys(e.metadata).length > 0;
        return (
          <Box component="li" key={e.id} sx={{ display: 'flex', gap: 2 }}>
            <Stack sx={{ alignItems: 'center' }}>
              <Box sx={{ width: 12, height: 12, borderRadius: '50%', bgcolor: 'primary.main', mt: 0.75 }} />
              {i < events.length - 1 && <Box sx={{ flex: 1, width: 2, bgcolor: 'divider' }} />}
            </Stack>
            <Box sx={{ pb: 2.5, minWidth: 0, flex: 1 }}>
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap' }}>
                <Typography sx={{ fontWeight: 600 }}>{humanize(e.action)}</Typography>
                <Chip size="small" variant="outlined" label={humanize(e.entity_type)} />
                {hasMeta && (
                  <Typography
                    component="button"
                    type="button"
                    onClick={() => setOpen(open === e.id ? null : e.id)}
                    sx={{
                      border: 0,
                      bgcolor: 'transparent',
                      color: 'primary.main',
                      cursor: 'pointer',
                      p: 0,
                      font: 'inherit',
                      fontSize: 13,
                    }}
                  >
                    {open === e.id ? 'Hide details' : 'Details'}
                  </Typography>
                )}
              </Stack>
              <Typography variant="body2" color="text.secondary">
                {formatDateTime(e.occurred_at)} · {e.actor_role ? humanize(e.actor_role) : 'System'}
              </Typography>
              <Collapse in={open === e.id}>
                <Box
                  component="pre"
                  sx={{
                    mt: 1,
                    p: 1.5,
                    bgcolor: 'action.hover',
                    borderRadius: 1,
                    fontSize: 12,
                    overflowX: 'auto',
                    m: 0,
                  }}
                >
                  {JSON.stringify(e.metadata, null, 2)}
                </Box>
              </Collapse>
            </Box>
          </Box>
        );
      })}
    </Box>
  );
}

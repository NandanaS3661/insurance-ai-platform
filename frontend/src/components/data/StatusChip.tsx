// Status label + colour (SDD §8.5 StatusChip). Text always present, never colour only.
import { Chip, type ChipProps } from '@mui/material';
import { humanize } from '../../utils/format';

const COLOURS: Record<string, ChipProps['color']> = {
  ACTIVE: 'success',
  PUBLISHED: 'success',
  ISSUED: 'info',
  ACCEPTED: 'success',
  DRAFT: 'default',
  INACTIVE: 'warning',
  RETIRED: 'default',
  EXPIRED: 'default',
  LOCKED: 'warning',
  DISABLED: 'error',
  ELIGIBLE: 'success',
  NOT_ELIGIBLE: 'error',
};

export function StatusChip({ status, size = 'small' }: { status: string; size?: ChipProps['size'] }) {
  const colour = COLOURS[status] ?? 'default';
  return (
    <Chip
      label={humanize(status)}
      color={colour}
      size={size}
      variant={colour === 'default' ? 'outlined' : 'filled'}
      sx={{ fontWeight: 600 }}
    />
  );
}

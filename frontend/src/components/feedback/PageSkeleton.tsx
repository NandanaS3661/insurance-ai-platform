import { Box, Skeleton, Stack } from '@mui/material';

/** Loading placeholder for whole pages (SDD §8.4). */
export function PageSkeleton() {
  return (
    <Box role="status" aria-live="polite" aria-label="Loading" sx={{ p: 3 }}>
      <Stack spacing={2}>
        <Skeleton variant="text" width="40%" height={40} />
        <Skeleton variant="rounded" height={120} />
        <Skeleton variant="rounded" height={240} />
      </Stack>
    </Box>
  );
}

import { Button, Stack, Typography } from '@mui/material';
import { Link as RouterLink } from 'react-router-dom';

export function NotFoundPage() {
  return (
    <Stack spacing={2} sx={{ p: 4, alignItems: 'flex-start' }}>
      <Typography variant="h4" component="h1">
        Page not found
      </Typography>
      <Typography color="text.secondary">The page you are looking for does not exist or has moved.</Typography>
      <Button variant="outlined" component={RouterLink} to="/">
        Back to home
      </Button>
    </Stack>
  );
}

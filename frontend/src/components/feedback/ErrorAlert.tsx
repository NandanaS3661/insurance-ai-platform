import { Alert, AlertTitle, Button, Typography } from '@mui/material';
import { describeError, toApiError } from '../../services/errors';

/** Standard load/submit error display with the request id for support (SDD §8.4). */
export function ErrorAlert({ error, onRetry, title }: { error: unknown; onRetry?: () => void; title?: string }) {
  const apiError = toApiError(error);
  return (
    <Alert
      severity="error"
      action={
        onRetry ? (
          <Button color="inherit" size="small" onClick={onRetry}>
            Retry
          </Button>
        ) : undefined
      }
    >
      {title && <AlertTitle>{title}</AlertTitle>}
      {describeError(error)}
      {apiError.requestId && (
        <Typography variant="caption" component="div" sx={{ mt: 0.5, opacity: 0.8 }}>
          Reference: {apiError.requestId}
        </Typography>
      )}
    </Alert>
  );
}

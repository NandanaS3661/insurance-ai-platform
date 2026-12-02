// Confirmation for destructive or decision actions, optionally with a required reason (SDD §8.5).
import {
  Alert,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  TextField,
} from '@mui/material';
import { useState, type ReactNode } from 'react';
import { describeError } from '../../services/errors';

interface Props {
  open: boolean;
  title: string;
  message: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  reason?: { label: string; min: number; max: number } | false;
  onClose: () => void;
  onConfirm: (reason: string) => Promise<unknown>;
}

export function ConfirmDialog({ open, title, message, confirmLabel, danger, reason, onClose, onConfirm }: Props) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const trimmed = text.trim();
  const reasonInvalid = reason ? trimmed.length < reason.min || trimmed.length > reason.max : false;

  const close = () => {
    if (busy) return;
    setText('');
    setError(null);
    onClose();
  };

  const confirm = async () => {
    setBusy(true);
    setError(null);
    try {
      await onConfirm(trimmed);
      setText('');
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onClose={close} fullWidth maxWidth="sm">
      <DialogTitle>{title}</DialogTitle>
      <DialogContent>
        <DialogContentText component="div">{message}</DialogContentText>
        {reason && (
          <TextField
            sx={{ mt: 2 }}
            label={reason.label}
            value={text}
            onChange={(e) => setText(e.target.value)}
            multiline
            minRows={2}
            required
            autoFocus
            helperText={`${trimmed.length}/${reason.max} — at least ${reason.min} characters`}
          />
        )}
        {error !== null && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {describeError(error)}
          </Alert>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={close} disabled={busy}>
          Cancel
        </Button>
        <Button
          variant="contained"
          color={danger ? 'error' : 'primary'}
          onClick={confirm}
          disabled={busy || reasonInvalid}
          startIcon={busy ? <CircularProgress size={16} color="inherit" /> : undefined}
        >
          {confirmLabel}
        </Button>
      </DialogActions>
    </Dialog>
  );
}

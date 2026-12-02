// S-03 Change password (SDD §8.8): ID-06. All sessions end; the user signs in again with the new password.
import { zodResolver } from '@hookform/resolvers/zod';
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  LinearProgress,
  Paper,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import { useState } from 'react';
import { useForm, useWatch } from 'react-hook-form';
import { useNavigate } from 'react-router-dom';
import { z } from 'zod';
import { useAuth } from '../../hooks/useAuth';
import { ROLE_HOME } from '../../routes/paths';
import { describeError, toApiError } from '../../services/errors';
import { changePassword } from '../../services/users';
import { passwordStrength } from './passwordStrength';

const schema = z
  .object({
    current_password: z.string().min(1, 'Enter your current password'),
    new_password: z.string().min(12, 'At least 12 characters').max(128, 'At most 128 characters'),
    confirm: z.string(),
  })
  .refine((v) => v.new_password === v.confirm, { path: ['confirm'], message: 'Passwords do not match' })
  .refine((v) => v.new_password !== v.current_password, { path: ['new_password'], message: 'Choose a new password' });
type Values = z.infer<typeof schema>;

const STRENGTH = ['Too short', 'Weak', 'Fair', 'Good', 'Strong'];
const STRENGTH_COLOUR = ['error', 'error', 'warning', 'info', 'success'] as const;

export function ChangePasswordPage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [error, setFormError] = useState<unknown>(null);
  const { register, handleSubmit, formState, setError, control } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { current_password: '', new_password: '', confirm: '' },
  });
  const next = useWatch({ control, name: 'new_password' });
  const strength = passwordStrength(next);

  const onSubmit = handleSubmit(async (v) => {
    setFormError(null);
    try {
      await changePassword(v.current_password, v.new_password);
      await logout().catch(() => undefined);
      navigate('/login?reason=password_changed', { replace: true });
    } catch (e) {
      const fields = toApiError(e).fieldErrors();
      if (fields.new_password) setError('new_password', { message: fields.new_password });
      else if (toApiError(e).code === 'INVALID_CREDENTIALS')
        setError('current_password', { message: 'Current password is incorrect' });
      else setFormError(e);
    }
  });

  return (
    <Box sx={{ display: 'grid', placeItems: 'center', py: 4 }}>
      <Paper sx={{ p: 4, width: '100%', maxWidth: 460 }} component="form" noValidate onSubmit={onSubmit}>
        <Typography variant="h5" component="h1">
          Change password
        </Typography>
        {user?.must_change_password && (
          <Alert severity="info" sx={{ mt: 2 }}>
            You're using a temporary password. Choose a new one to continue.
          </Alert>
        )}
        <Stack spacing={2} sx={{ mt: 3 }}>
          <TextField
            type="password"
            label="Current password"
            autoComplete="current-password"
            {...register('current_password')}
            error={Boolean(formState.errors.current_password)}
            helperText={formState.errors.current_password?.message}
          />
          <Box>
            <TextField
              type="password"
              label="New password"
              autoComplete="new-password"
              {...register('new_password')}
              error={Boolean(formState.errors.new_password)}
              helperText={
                formState.errors.new_password?.message ?? 'At least 12 characters; must not contain your email name'
              }
            />
            {next && (
              <Box sx={{ mt: 1 }} aria-live="polite">
                <LinearProgress
                  variant="determinate"
                  value={(strength / 4) * 100}
                  color={STRENGTH_COLOUR[strength]}
                  sx={{ height: 6, borderRadius: 3 }}
                />
                <Typography variant="caption" color="text.secondary">
                  Strength: {STRENGTH[strength]}
                </Typography>
              </Box>
            )}
          </Box>
          <TextField
            type="password"
            label="Confirm new password"
            autoComplete="new-password"
            {...register('confirm')}
            error={Boolean(formState.errors.confirm)}
            helperText={formState.errors.confirm?.message}
          />
          {error !== null && <Alert severity="error">{describeError(error)}</Alert>}
          <Typography variant="body2" color="text.secondary">
            You'll be signed out of all devices and asked to sign in with your new password.
          </Typography>
          <Stack direction="row" spacing={1} sx={{ justifyContent: 'flex-end' }}>
            {user && !user.must_change_password && (
              <Button onClick={() => navigate(`${ROLE_HOME[user.role]}/profile`)}>Cancel</Button>
            )}
            <Button
              type="submit"
              variant="contained"
              disabled={formState.isSubmitting}
              startIcon={formState.isSubmitting ? <CircularProgress size={16} color="inherit" /> : undefined}
            >
              Change password
            </Button>
          </Stack>
        </Stack>
      </Paper>
    </Box>
  );
}

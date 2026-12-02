// S-01 Login (SDD §8.8): ID-02; role redirect; locked/disabled/expired messages.
import { zodResolver } from '@hookform/resolvers/zod';
import { Alert, Box, Button, CircularProgress, Paper, Stack, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { z } from 'zod';
import { useAuth } from '../../hooks/useAuth';
import { PATHS, ROLE_HOME } from '../../routes/paths';
import { toApiError } from '../../services/errors';

const schema = z.object({
  email: z.string().trim().min(1, 'Email is required').email('Enter a valid email address').max(254),
  password: z.string().min(1, 'Password is required'),
});
type FormValues = z.infer<typeof schema>;

function loginErrorMessage(error: unknown): string {
  const e = toApiError(error);
  if (e.code === 'INVALID_CREDENTIALS') return 'Email or password is incorrect.';
  if (e.code === 'ACCOUNT_LOCKED') {
    const until = e.details.find((d) => d.field === 'locked_until')?.issue;
    return until
      ? `Your account is locked until ${new Date(until).toLocaleTimeString('en-IN')}.`
      : 'Your account is temporarily locked.';
  }
  if (e.code === 'ACCOUNT_DISABLED') return 'Your account is disabled. Please contact support.';
  if (e.status === 429) return 'Too many attempts. Please wait a minute and try again.';
  if (e.status === 0 || e.status >= 500) return 'The service is unavailable. Please try again shortly.';
  return e.message;
}

export function LoginPage() {
  const { login, user, status } = useAuth();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { email: '', password: '' } });

  if (status === 'authenticated' && user) {
    return <Navigate to={user.must_change_password ? PATHS.changePassword : ROLE_HOME[user.role]} replace />;
  }

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      const u = await login(values.email.trim().toLowerCase(), values.password);
      const next = params.get('next');
      const target = u.must_change_password
        ? PATHS.changePassword
        : next && next.startsWith(ROLE_HOME[u.role])
          ? next
          : ROLE_HOME[u.role];
      navigate(target, { replace: true });
    } catch (error) {
      setFormError(loginErrorMessage(error));
    }
  });

  return (
    <Box sx={{ display: 'flex', justifyContent: 'center' }}>
      <Paper component="section" sx={{ p: 4, width: '100%', maxWidth: 420 }} aria-labelledby="login-title">
        <Typography id="login-title" variant="h5" component="h1" gutterBottom>
          Log in
        </Typography>
        {params.get('reason') === 'password_changed' && (
          <Alert severity="success" sx={{ mb: 2 }}>
            Password changed. Sign in with your new password.
          </Alert>
        )}
        {params.get('reason') === 'session_expired' && (
          <Alert severity="info" sx={{ mb: 2 }}>
            Your session expired. Please log in again.
          </Alert>
        )}
        {formError && (
          <Alert severity="error" sx={{ mb: 2 }} role="alert">
            {formError}
          </Alert>
        )}
        <Stack component="form" spacing={2} noValidate onSubmit={onSubmit}>
          <TextField
            label="Email"
            type="email"
            autoComplete="email"
            autoFocus
            {...register('email')}
            error={Boolean(errors.email)}
            helperText={errors.email?.message}
          />
          <TextField
            label="Password"
            type="password"
            autoComplete="current-password"
            {...register('password')}
            error={Boolean(errors.password)}
            helperText={errors.password?.message}
          />
          <Button type="submit" variant="contained" size="large" disabled={isSubmitting}>
            {isSubmitting ? <CircularProgress size={24} aria-label="Logging in" /> : 'Log in'}
          </Button>
        </Stack>
      </Paper>
    </Box>
  );
}

// C-16 / G-12 / AD-16 Profile and settings (SDD §8.8): ID-10, ID-11, change password, sign out everywhere.
import LockResetIcon from '@mui/icons-material/LockReset';
import LogoutIcon from '@mui/icons-material/Logout';
import { zodResolver } from '@hookform/resolvers/zod';
import {
  Alert,
  Avatar,
  Box,
  Button,
  Card,
  CardContent,
  CircularProgress,
  Grid,
  Skeleton,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { Link as RouterLink, useNavigate } from 'react-router-dom';
import type { z } from 'zod';
import { PageHeader } from '../../components/data/PageHeader';
import { StatusChip } from '../../components/data/StatusChip';
import { ConfirmDialog } from '../../components/feedback/ConfirmDialog';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { useAuth } from '../../hooks/useAuth';
import { useToast } from '../../hooks/useToast';
import { PATHS } from '../../routes/paths';
import { describeError, toApiError } from '../../services/errors';
import { getMe, logoutAll, updateMe } from '../../services/users';
import type { UserDetail } from '../../types/users';
import { formatDateTime, humanize } from '../../utils/format';
import { profileSchema } from './profileSchema';

type ProfileForm = z.infer<typeof profileSchema>;

const toForm = (u: UserDetail): ProfileForm => ({
  full_name: u.full_name,
  phone: u.profile.phone ?? '',
  date_of_birth: u.profile.date_of_birth ?? '',
  address_line1: u.profile.address_line1 ?? '',
  address_line2: u.profile.address_line2 ?? '',
  city: u.profile.city ?? '',
  state: u.profile.state ?? '',
  postal_code: u.profile.postal_code ?? '',
  country_code: u.profile.country_code ?? '',
});

export function ProfilePage() {
  const me = useQuery({ queryKey: ['me'], queryFn: getMe });
  if (me.isPending) return <Skeleton variant="rounded" height={480} />;
  if (me.isError) return <ErrorAlert error={me.error} onRetry={() => me.refetch()} />;
  return <ProfileEditor key={me.data.version} user={me.data} />;
}

function ProfileEditor({ user }: { user: UserDetail }) {
  const queryClient = useQueryClient();
  const { updateUser, user: session, logout } = useAuth();
  const notify = useToast();
  const navigate = useNavigate();
  const [confirmAll, setConfirmAll] = useState(false);
  const form = useForm<ProfileForm>({ resolver: zodResolver(profileSchema), defaultValues: toForm(user) });
  const { register, handleSubmit, formState, setError, reset } = form;

  const save = useMutation({
    mutationFn: (values: ProfileForm) => {
      const changed: Record<string, string | null> = {};
      const before = toForm(user);
      for (const [k, v] of Object.entries(values) as [keyof ProfileForm, string][]) {
        if (v !== before[k])
          changed[k] = v === '' && k !== 'full_name' ? null : k === 'country_code' ? v.toUpperCase() : v;
      }
      return updateMe({ ...changed, version: user.version });
    },
    onSuccess: (updated) => {
      queryClient.setQueryData(['me'], updated);
      if (session) updateUser({ ...session, full_name: updated.full_name });
      reset(toForm(updated));
      notify('Profile saved');
    },
    onError: (error) => {
      for (const [field, issue] of Object.entries(toApiError(error).fieldErrors())) {
        if (field in toForm(user)) setError(field as keyof ProfileForm, { message: issue });
      }
    },
  });

  const conflict = save.isError && toApiError(save.error).code === 'VERSION_CONFLICT';
  const initials = user.full_name
    .split(' ')
    .map((p) => p[0])
    .slice(0, 2)
    .join('')
    .toUpperCase();
  const field = (name: keyof ProfileForm, label: string, extra: object = {}) => (
    <TextField
      label={label}
      {...register(name)}
      error={Boolean(formState.errors[name])}
      helperText={formState.errors[name]?.message}
      {...extra}
    />
  );

  return (
    <>
      <PageHeader title="Profile and settings" />
      <Grid container spacing={3}>
        <Grid size={{ xs: 12, md: 4 }}>
          <Card>
            <CardContent sx={{ textAlign: 'center' }}>
              <Avatar sx={{ width: 72, height: 72, mx: 'auto', bgcolor: 'primary.main', fontSize: 28 }}>
                {initials}
              </Avatar>
              <Typography variant="h6" sx={{ mt: 1.5 }}>
                {user.full_name}
              </Typography>
              <Typography color="text.secondary">{user.email}</Typography>
              <Stack direction="row" spacing={1} sx={{ justifyContent: 'center', mt: 1.5 }}>
                <StatusChip status={user.status} />
                <StatusChip status={user.role} />
              </Stack>
              <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 2 }}>
                Last sign-in {formatDateTime(user.last_login_at)}
              </Typography>
            </CardContent>
          </Card>
          <Card sx={{ mt: 3 }}>
            <CardContent>
              <Typography variant="h6" component="h2" sx={{ mb: 2 }}>
                Security
              </Typography>
              <Stack spacing={1.5}>
                <Button
                  variant="outlined"
                  component={RouterLink}
                  to={PATHS.changePassword}
                  startIcon={<LockResetIcon />}
                >
                  Change password
                </Button>
                <Button
                  variant="outlined"
                  color="warning"
                  startIcon={<LogoutIcon />}
                  onClick={() => setConfirmAll(true)}
                >
                  Sign out of all devices
                </Button>
              </Stack>
            </CardContent>
          </Card>
        </Grid>
        <Grid size={{ xs: 12, md: 8 }}>
          <Card component="form" noValidate onSubmit={handleSubmit((v) => save.mutate(v))}>
            <CardContent>
              <Typography variant="h6" component="h2" sx={{ mb: 2 }}>
                Personal details
              </Typography>
              {conflict && (
                <Alert
                  severity="warning"
                  sx={{ mb: 2 }}
                  action={
                    <Button
                      color="inherit"
                      size="small"
                      onClick={() => queryClient.invalidateQueries({ queryKey: ['me'] })}
                    >
                      Reload
                    </Button>
                  }
                >
                  Your profile was changed elsewhere. Reload to see the latest details.
                </Alert>
              )}
              {save.isError && !conflict && toApiError(save.error).status !== 422 && (
                <Alert severity="error" sx={{ mb: 2 }}>
                  {describeError(save.error)}
                </Alert>
              )}
              <Grid container spacing={2}>
                <Grid size={{ xs: 12, sm: 6 }}>{field('full_name', 'Full name', { required: true })}</Grid>
                <Grid size={{ xs: 12, sm: 6 }}>
                  {field('phone', 'Mobile number', { placeholder: '+919800000010' })}
                </Grid>
                <Grid size={{ xs: 12, sm: 6 }}>
                  {field('date_of_birth', 'Date of birth', {
                    type: 'date',
                    slotProps: { inputLabel: { shrink: true } },
                  })}
                </Grid>
                <Grid size={12}>{field('address_line1', 'Address line 1')}</Grid>
                <Grid size={12}>{field('address_line2', 'Address line 2')}</Grid>
                <Grid size={{ xs: 12, sm: 6 }}>{field('city', 'City')}</Grid>
                <Grid size={{ xs: 12, sm: 6 }}>{field('state', 'State')}</Grid>
                <Grid size={{ xs: 6 }}>{field('postal_code', 'Postal code')}</Grid>
                <Grid size={{ xs: 6 }}>{field('country_code', 'Country', { placeholder: 'IN' })}</Grid>
              </Grid>
              <Box sx={{ mt: 3, display: 'flex', gap: 1, justifyContent: 'flex-end' }}>
                <Button disabled={!formState.isDirty || save.isPending} onClick={() => reset(toForm(user))}>
                  Discard changes
                </Button>
                <Button
                  type="submit"
                  variant="contained"
                  disabled={!formState.isDirty || save.isPending}
                  startIcon={save.isPending ? <CircularProgress size={16} color="inherit" /> : undefined}
                >
                  Save
                </Button>
              </Box>
            </CardContent>
          </Card>
        </Grid>
      </Grid>
      <ConfirmDialog
        open={confirmAll}
        title="Sign out of all devices?"
        message={`You'll be signed out everywhere, including this browser. Role: ${humanize(user.role)}.`}
        confirmLabel="Sign out everywhere"
        danger
        onClose={() => setConfirmAll(false)}
        onConfirm={async () => {
          await logoutAll();
          await logout().catch(() => undefined);
          navigate('/login', { replace: true });
        }}
      />
    </>
  );
}

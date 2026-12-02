// AD-02a User detail (SDD §8.8): profile (editable, ID-23), status panel, audit trail (ID-AUD entity_id).
import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import { zodResolver } from '@hookform/resolvers/zod';
import {
  Alert,
  Avatar,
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
import { Link as RouterLink, useParams } from 'react-router-dom';
import { AuditTimeline } from '../../components/data/AuditTimeline';
import { StatusChip } from '../../components/data/StatusChip';
import { ConfirmDialog } from '../../components/feedback/ConfirmDialog';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { useAuth } from '../../hooks/useAuth';
import { useToast } from '../../hooks/useToast';
import { describeError, toApiError } from '../../services/errors';
import { getUser, listAudit, resetPassword, setUserStatus, unlockUser, updateUser } from '../../services/users';
import type { UserDetail } from '../../types/users';
import { formatDate, formatDateTime, humanize } from '../../utils/format';
import { profileSchema } from '../profile/profileSchema';
import { TempPasswordDialog } from './UsersPage';
import type { z } from 'zod';

type Form = z.infer<typeof profileSchema>;
const toForm = (u: UserDetail): Form => ({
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

export function UserDetailPage() {
  const { userId = '' } = useParams();
  const user = useQuery({ queryKey: ['users', 'detail', userId], queryFn: () => getUser(userId) });
  const audit = useQuery({
    queryKey: ['users', 'audit', userId],
    queryFn: () => listAudit('users', { entity_id: userId, page_size: 50 }),
  });
  if (user.isPending) return <Skeleton variant="rounded" height={420} />;
  if (user.isError) return <ErrorAlert error={user.error} onRetry={() => user.refetch()} />;
  return (
    <Stack spacing={3}>
      <Button component={RouterLink} to="/admin/users" startIcon={<ArrowBackIcon />} sx={{ alignSelf: 'flex-start' }}>
        All users
      </Button>
      <Grid container spacing={3}>
        <Grid size={{ xs: 12, md: 4 }}>
          <StatusPanel user={user.data} />
        </Grid>
        <Grid size={{ xs: 12, md: 8 }}>
          <EditProfile key={user.data.version} user={user.data} />
          <Card sx={{ mt: 3 }}>
            <CardContent>
              <Typography variant="h6" component="h2" sx={{ mb: 2 }}>
                Activity
              </Typography>
              {audit.isError ? (
                <ErrorAlert error={audit.error} />
              ) : audit.data ? (
                <AuditTimeline events={audit.data.items} />
              ) : (
                <Skeleton height={120} />
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </Stack>
  );
}

function StatusPanel({ user: u }: { user: UserDetail }) {
  const { user: me } = useAuth();
  const queryClient = useQueryClient();
  const notify = useToast();
  const [dialog, setDialog] = useState<'status' | 'reset' | null>(null);
  const [temp, setTemp] = useState<string | null>(null);
  const self = me?.id === u.id;
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['users'] });
  const unlock = useMutation({
    mutationFn: () => unlockUser(u.id),
    onSuccess: () => {
      notify('User unlocked');
      void refresh();
    },
  });

  return (
    <Card>
      <CardContent sx={{ textAlign: 'center' }}>
        <Avatar sx={{ width: 72, height: 72, mx: 'auto', fontSize: 28, bgcolor: 'primary.main' }}>
          {u.full_name.slice(0, 1)}
        </Avatar>
        <Typography variant="h6" sx={{ mt: 1.5 }}>
          {u.full_name}
        </Typography>
        <Typography color="text.secondary">{u.email}</Typography>
        <Stack direction="row" spacing={1} sx={{ justifyContent: 'center', mt: 1.5 }}>
          <StatusChip status={u.status} />
          <StatusChip status={u.role} />
        </Stack>
        {u.deleted && (
          <Alert severity="error" sx={{ mt: 2 }}>
            This account was deleted.
          </Alert>
        )}
        <Stack spacing={0.5} sx={{ mt: 2, textAlign: 'left' }}>
          <Typography variant="body2">Created: {formatDate(u.created_at)}</Typography>
          <Typography variant="body2">Last sign-in: {formatDateTime(u.last_login_at)}</Typography>
          {u.must_change_password && (
            <Typography variant="body2" color="warning.main">
              Must change password at next sign-in
            </Typography>
          )}
        </Stack>
        {!self && !u.deleted && (
          <Stack spacing={1} sx={{ mt: 3 }}>
            <Button
              variant="outlined"
              color={u.status === 'DISABLED' ? 'primary' : 'error'}
              onClick={() => setDialog('status')}
            >
              {u.status === 'DISABLED' ? 'Enable account' : 'Disable account'}
            </Button>
            {u.status === 'LOCKED' && (
              <Button variant="outlined" onClick={() => unlock.mutate()} disabled={unlock.isPending}>
                Unlock
              </Button>
            )}
            <Button variant="outlined" onClick={() => setDialog('reset')}>
              Reset password
            </Button>
            {unlock.isError && <Alert severity="error">{describeError(unlock.error)}</Alert>}
          </Stack>
        )}
      </CardContent>
      <ConfirmDialog
        open={dialog === 'status'}
        title={u.status === 'DISABLED' ? 'Enable account' : 'Disable account'}
        message={
          u.status === 'DISABLED'
            ? 'They will be able to sign in again.'
            : 'They will be signed out and cannot sign in.'
        }
        confirmLabel={u.status === 'DISABLED' ? 'Enable' : 'Disable'}
        danger={u.status !== 'DISABLED'}
        reason={{ label: 'Reason', min: 5, max: 500 }}
        onClose={() => setDialog(null)}
        onConfirm={async (reason) => {
          await setUserStatus(u.id, u.status === 'DISABLED' ? 'ACTIVE' : 'DISABLED', reason, u.version);
          notify('Status updated');
          await refresh();
        }}
      />
      <ConfirmDialog
        open={dialog === 'reset'}
        title="Reset password"
        message="A temporary password is created and shown once; all their sessions end."
        confirmLabel="Reset password"
        onClose={() => setDialog(null)}
        onConfirm={async () => {
          const res = await resetPassword(u.id);
          setTemp(res.temporary_password);
          await refresh();
        }}
      />
      <TempPasswordDialog value={temp ? { email: u.email, password: temp } : null} onClose={() => setTemp(null)} />
    </Card>
  );
}

function EditProfile({ user }: { user: UserDetail }) {
  const queryClient = useQueryClient();
  const notify = useToast();
  const { register, handleSubmit, formState, reset, setError } = useForm<Form>({
    resolver: zodResolver(profileSchema),
    defaultValues: toForm(user),
  });
  const save = useMutation({
    mutationFn: (values: Form) => {
      const before = toForm(user);
      const changed: Record<string, string | null> = {};
      for (const [k, v] of Object.entries(values) as [keyof Form, string][]) {
        if (v !== before[k])
          changed[k] = v === '' && k !== 'full_name' ? null : k === 'country_code' ? v.toUpperCase() : v;
      }
      return updateUser(user.id, { ...changed, version: user.version });
    },
    onSuccess: (u) => {
      queryClient.setQueryData(['users', 'detail', user.id], u);
      void queryClient.invalidateQueries({ queryKey: ['users', 'audit', user.id] });
      notify('Profile saved');
    },
    onError: (e) => {
      for (const [f, msg] of Object.entries(toApiError(e).fieldErrors())) {
        if (f in toForm(user)) setError(f as keyof Form, { message: msg });
      }
    },
  });
  const f = (name: keyof Form, label: string, extra: object = {}) => (
    <TextField
      label={label}
      {...register(name)}
      error={Boolean(formState.errors[name])}
      helperText={formState.errors[name]?.message}
      disabled={user.deleted}
      {...extra}
    />
  );
  return (
    <Card component="form" noValidate onSubmit={handleSubmit((v) => save.mutate(v))}>
      <CardContent>
        <Typography variant="h6" component="h2" sx={{ mb: 2 }}>
          Profile · {humanize(user.role)}
        </Typography>
        {save.isError && toApiError(save.error).status !== 422 && (
          <Alert severity={toApiError(save.error).code === 'VERSION_CONFLICT' ? 'warning' : 'error'} sx={{ mb: 2 }}>
            {toApiError(save.error).code === 'VERSION_CONFLICT'
              ? 'This user was changed by someone else. Reload the page.'
              : describeError(save.error)}
          </Alert>
        )}
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, sm: 6 }}>{f('full_name', 'Full name')}</Grid>
          <Grid size={{ xs: 12, sm: 6 }}>{f('phone', 'Mobile number')}</Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            {f('date_of_birth', 'Date of birth', { type: 'date', slotProps: { inputLabel: { shrink: true } } })}
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>{f('country_code', 'Country')}</Grid>
          <Grid size={12}>{f('address_line1', 'Address line 1')}</Grid>
          <Grid size={{ xs: 12, sm: 4 }}>{f('city', 'City')}</Grid>
          <Grid size={{ xs: 12, sm: 4 }}>{f('state', 'State')}</Grid>
          <Grid size={{ xs: 12, sm: 4 }}>{f('postal_code', 'Postal code')}</Grid>
        </Grid>
        <Stack direction="row" spacing={1} sx={{ justifyContent: 'flex-end', mt: 2 }}>
          <Button disabled={!formState.isDirty} onClick={() => reset(toForm(user))}>
            Discard
          </Button>
          <Button
            type="submit"
            variant="contained"
            disabled={!formState.isDirty || save.isPending}
            startIcon={save.isPending ? <CircularProgress size={16} color="inherit" /> : undefined}
          >
            Save
          </Button>
        </Stack>
      </CardContent>
    </Card>
  );
}

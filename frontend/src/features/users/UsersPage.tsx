// AD-02 User management (SDD §8.8): filters, debounced search, create dialog (temporary password shown once),
// row actions: disable/enable, unlock, reset password, delete.
import AddIcon from '@mui/icons-material/Add';
import ContentCopyIcon from '@mui/icons-material/ContentCopy';
import MoreVertIcon from '@mui/icons-material/MoreVert';
import SearchIcon from '@mui/icons-material/Search';
import { zodResolver } from '@hookform/resolvers/zod';
import {
  Alert,
  AlertTitle,
  Avatar,
  Button,
  Card,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  InputAdornment,
  Menu,
  MenuItem,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  TableSortLabel,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { Link as RouterLink, useNavigate } from 'react-router-dom';
import { z } from 'zod';
import { PageHeader } from '../../components/data/PageHeader';
import { StatusChip } from '../../components/data/StatusChip';
import { ConfirmDialog } from '../../components/feedback/ConfirmDialog';
import { EmptyState } from '../../components/feedback/EmptyState';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { useAuth } from '../../hooks/useAuth';
import { useDebounced } from '../../hooks/useDebounced';
import { useToast } from '../../hooks/useToast';
import { describeError, toApiError } from '../../services/errors';
import { newIdempotencyKey } from '../../services/http';
import {
  createUser,
  deleteUser,
  getUser,
  listUsers,
  resetPassword,
  setUserStatus,
  unlockUser,
} from '../../services/users';
import type { Role } from '../../types/api';
import type { UserStatus, UserSummary } from '../../types/users';
import { formatDate, humanize } from '../../utils/format';

type Action = 'disable' | 'enable' | 'unlock' | 'reset' | 'delete';

export function UsersPage() {
  const [role, setRole] = useState<Role | ''>('');
  const [status, setStatus] = useState<UserStatus | ''>('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(10);
  const [sort, setSort] = useState('-created_at');
  const [creating, setCreating] = useState(false);
  const [menu, setMenu] = useState<{ anchor: HTMLElement; user: UserSummary } | null>(null);
  const [action, setAction] = useState<{ kind: Action; user: UserSummary } | null>(null);
  const [tempPassword, setTempPassword] = useState<{ email: string; password: string } | null>(null);
  const q = useDebounced(search.trim(), 400);
  const queryClient = useQueryClient();
  const notify = useToast();
  const navigate = useNavigate();
  const { user: me } = useAuth();

  const users = useQuery({
    queryKey: ['users', 'list', role, status, q.length >= 2 ? q : '', page, pageSize, sort],
    queryFn: () => listUsers({ role, status, q: q.length >= 2 ? q : '', page: page + 1, page_size: pageSize, sort }),
    placeholderData: keepPreviousData,
  });

  const refresh = () => queryClient.invalidateQueries({ queryKey: ['users'] });
  const sortBy = (field: string) => setSort(sort === field ? `-${field}` : field);
  const sortDir = (field: string) => (sort === field ? 'asc' : sort === `-${field}` ? 'desc' : false);

  const run = async (kind: Action, u: UserSummary, reason: string) => {
    const detail = await getUser(u.id); // fresh optimistic-lock version
    if (kind === 'disable' || kind === 'enable') {
      await setUserStatus(u.id, kind === 'disable' ? 'DISABLED' : 'ACTIVE', reason, detail.version);
      notify(`${u.full_name} ${kind === 'disable' ? 'disabled' : 'enabled'}`);
    } else if (kind === 'unlock') {
      await unlockUser(u.id);
      notify(`${u.full_name} unlocked`);
    } else if (kind === 'reset') {
      const res = await resetPassword(u.id);
      setTempPassword({ email: u.email, password: res.temporary_password });
    } else {
      await deleteUser(u.id, detail.version);
      notify(`${u.full_name} deleted`);
    }
    await refresh();
  };

  const ACTION_TEXT: Record<Action, { title: string; label: string; danger?: boolean; reason?: boolean; msg: string }> =
    {
      disable: {
        title: 'Disable user',
        label: 'Disable',
        danger: true,
        reason: true,
        msg: 'They will be signed out and cannot sign in until enabled.',
      },
      enable: { title: 'Enable user', label: 'Enable', reason: true, msg: 'They will be able to sign in again.' },
      unlock: { title: 'Unlock user', label: 'Unlock', msg: 'Clears failed sign-in attempts.' },
      reset: {
        title: 'Reset password',
        label: 'Reset password',
        msg: 'A temporary password is created and shown once. They must change it at next sign-in; all their sessions end.',
      },
      delete: {
        title: 'Delete user',
        label: 'Delete',
        danger: true,
        msg: 'The account is removed and can no longer sign in. History is kept for audit.',
      },
    };

  return (
    <>
      <PageHeader
        title="Users"
        subtitle="Create accounts, manage access and help users who are locked out."
        actions={
          <Button variant="contained" startIcon={<AddIcon />} onClick={() => setCreating(true)}>
            New user
          </Button>
        }
      />
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} sx={{ mb: 2 }}>
        <TextField
          placeholder="Search name or email"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(0);
          }}
          slotProps={{
            input: {
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon />
                </InputAdornment>
              ),
            },
            htmlInput: { 'aria-label': 'Search users' },
          }}
          sx={{ maxWidth: { md: 360 } }}
        />
        <TextField
          select
          label="Role"
          value={role}
          onChange={(e) => {
            setRole(e.target.value as Role | '');
            setPage(0);
          }}
          sx={{ width: { md: 160 } }}
        >
          <MenuItem value="">All roles</MenuItem>
          {(['CLIENT', 'AGENT', 'ADMIN'] as const).map((r) => (
            <MenuItem key={r} value={r}>
              {humanize(r)}
            </MenuItem>
          ))}
        </TextField>
        <TextField
          select
          label="Status"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value as UserStatus | '');
            setPage(0);
          }}
          sx={{ width: { md: 160 } }}
        >
          <MenuItem value="">All statuses</MenuItem>
          {(['ACTIVE', 'LOCKED', 'DISABLED'] as const).map((s) => (
            <MenuItem key={s} value={s}>
              {humanize(s)}
            </MenuItem>
          ))}
        </TextField>
      </Stack>

      {users.isError && <ErrorAlert error={users.error} onRetry={() => users.refetch()} />}
      {users.data && users.data.total === 0 ? (
        <EmptyState title="No users match" description="Try a different search or filter." />
      ) : (
        <Card>
          <TableContainer sx={{ opacity: users.isPlaceholderData ? 0.6 : 1 }}>
            <Table>
              <TableHead>
                <TableRow>
                  <TableCell>
                    <TableSortLabel
                      active={Boolean(sortDir('full_name'))}
                      direction={sortDir('full_name') || 'asc'}
                      onClick={() => sortBy('full_name')}
                    >
                      User
                    </TableSortLabel>
                  </TableCell>
                  <TableCell>Role</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell sx={{ display: { xs: 'none', md: 'table-cell' } }}>
                    <TableSortLabel
                      active={Boolean(sortDir('created_at'))}
                      direction={sortDir('created_at') || 'desc'}
                      onClick={() => sortBy('created_at')}
                    >
                      Created
                    </TableSortLabel>
                  </TableCell>
                  <TableCell align="right">Actions</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {users.isPending && (
                  <TableRow>
                    <TableCell colSpan={5} align="center" sx={{ py: 6 }}>
                      <CircularProgress aria-label="Loading users" />
                    </TableCell>
                  </TableRow>
                )}
                {users.data?.items.map((u) => (
                  <TableRow
                    key={u.id}
                    hover
                    sx={{ cursor: 'pointer' }}
                    onClick={() => navigate(`/admin/users/${u.id}`)}
                  >
                    <TableCell>
                      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
                        <Avatar
                          sx={{
                            width: 34,
                            height: 34,
                            fontSize: 14,
                            bgcolor:
                              u.role === 'ADMIN' ? '#7c3aed' : u.role === 'AGENT' ? 'secondary.main' : 'primary.main',
                          }}
                        >
                          {u.full_name.slice(0, 1).toUpperCase()}
                        </Avatar>
                        <div>
                          <Typography
                            component={RouterLink}
                            to={`/admin/users/${u.id}`}
                            onClick={(e) => e.stopPropagation()}
                            sx={{
                              fontWeight: 600,
                              color: 'text.primary',
                              textDecoration: 'none',
                              '&:hover': { textDecoration: 'underline' },
                            }}
                          >
                            {u.full_name}
                          </Typography>
                          <Typography variant="body2" color="text.secondary">
                            {u.email}
                          </Typography>
                        </div>
                      </Stack>
                    </TableCell>
                    <TableCell>{humanize(u.role)}</TableCell>
                    <TableCell>
                      <StatusChip status={u.status} />
                      {u.must_change_password && (
                        <Typography variant="caption" color="text.secondary" component="div">
                          Temporary password
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell sx={{ display: { xs: 'none', md: 'table-cell' } }}>{formatDate(u.created_at)}</TableCell>
                    <TableCell align="right" onClick={(e) => e.stopPropagation()}>
                      <Tooltip title={u.id === me?.id ? 'This is you' : 'Actions'}>
                        <span>
                          <IconButton
                            aria-label={`Actions for ${u.full_name}`}
                            disabled={u.id === me?.id}
                            onClick={(e) => setMenu({ anchor: e.currentTarget, user: u })}
                          >
                            <MoreVertIcon />
                          </IconButton>
                        </span>
                      </Tooltip>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
          <TablePagination
            component="div"
            count={users.data?.total ?? 0}
            page={page}
            rowsPerPage={pageSize}
            onPageChange={(_, p) => setPage(p)}
            onRowsPerPageChange={(e) => {
              setPageSize(Number(e.target.value));
              setPage(0);
            }}
            rowsPerPageOptions={[10, 20, 50]}
          />
        </Card>
      )}

      <Menu anchorEl={menu?.anchor} open={menu !== null} onClose={() => setMenu(null)}>
        {menu &&
          (menu.user.status === 'DISABLED'
            ? [
                <MenuItem
                  key="enable"
                  onClick={() => {
                    setAction({ kind: 'enable', user: menu.user });
                    setMenu(null);
                  }}
                >
                  Enable
                </MenuItem>,
              ]
            : [
                <MenuItem
                  key="disable"
                  onClick={() => {
                    setAction({ kind: 'disable', user: menu.user });
                    setMenu(null);
                  }}
                >
                  Disable
                </MenuItem>,
              ])}
        {menu?.user.status === 'LOCKED' && (
          <MenuItem
            onClick={() => {
              setAction({ kind: 'unlock', user: menu.user });
              setMenu(null);
            }}
          >
            Unlock
          </MenuItem>
        )}
        {menu && (
          <MenuItem
            onClick={() => {
              setAction({ kind: 'reset', user: menu.user });
              setMenu(null);
            }}
          >
            Reset password
          </MenuItem>
        )}
        {menu && (
          <MenuItem
            sx={{ color: 'error.main' }}
            onClick={() => {
              setAction({ kind: 'delete', user: menu.user });
              setMenu(null);
            }}
          >
            Delete
          </MenuItem>
        )}
      </Menu>

      {action && (
        <ConfirmDialog
          open
          title={`${ACTION_TEXT[action.kind].title}: ${action.user.full_name}`}
          message={ACTION_TEXT[action.kind].msg}
          confirmLabel={ACTION_TEXT[action.kind].label}
          danger={ACTION_TEXT[action.kind].danger}
          reason={ACTION_TEXT[action.kind].reason ? { label: 'Reason', min: 5, max: 500 } : false}
          onClose={() => setAction(null)}
          onConfirm={(reason) => run(action.kind, action.user, reason)}
        />
      )}

      <CreateUserDialog
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={(email, password) => {
          setCreating(false);
          void refresh();
          if (password) setTempPassword({ email, password });
        }}
      />
      <TempPasswordDialog value={tempPassword} onClose={() => setTempPassword(null)} />
    </>
  );
}

const createSchema = z.object({
  email: z.string().trim().email('Enter a valid email').max(254),
  full_name: z.string().trim().min(2, 'At least 2 characters').max(120),
  role: z.enum(['CLIENT', 'AGENT', 'ADMIN']),
  phone: z
    .string()
    .trim()
    .refine((v) => v === '' || /^\+[1-9]\d{7,14}$/.test(v), 'International format, e.g. +919800000010'),
});
type CreateValues = z.infer<typeof createSchema>;

function CreateUserDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (email: string, password: string | null) => void;
}) {
  const [key, setKey] = useState(newIdempotencyKey);
  const { register, handleSubmit, formState, reset, setError } = useForm<CreateValues>({
    resolver: zodResolver(createSchema),
    defaultValues: { email: '', full_name: '', role: 'CLIENT', phone: '' },
  });
  const create = useMutation({
    mutationFn: (v: CreateValues) => createUser({ ...v, email: v.email.toLowerCase(), phone: v.phone || null }, key),
    onSuccess: (res) => {
      reset();
      setKey(newIdempotencyKey());
      onCreated(res.user.email, res.temporary_password);
    },
    onError: (e) => {
      const err = toApiError(e);
      if (err.code === 'EMAIL_ALREADY_REGISTERED') setError('email', { message: 'This email is already registered' });
      for (const [f, msg] of Object.entries(err.fieldErrors())) {
        if (f === 'email' || f === 'full_name' || f === 'phone') setError(f, { message: msg });
      }
    },
  });
  const close = () => {
    if (create.isPending) return;
    reset();
    create.reset();
    onClose();
  };
  return (
    <Dialog open={open} onClose={close} fullWidth maxWidth="sm">
      <form noValidate onSubmit={handleSubmit((v) => create.mutate(v))}>
        <DialogTitle>New user</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            <TextField
              label="Email"
              required
              autoFocus
              {...register('email')}
              error={Boolean(formState.errors.email)}
              helperText={formState.errors.email?.message}
            />
            <TextField
              label="Full name"
              required
              {...register('full_name')}
              error={Boolean(formState.errors.full_name)}
              helperText={formState.errors.full_name?.message}
            />
            <TextField select label="Role" defaultValue="CLIENT" {...register('role')}>
              <MenuItem value="CLIENT">Client</MenuItem>
              <MenuItem value="AGENT">Agent</MenuItem>
              <MenuItem value="ADMIN">Admin</MenuItem>
            </TextField>
            <TextField
              label="Mobile (optional)"
              placeholder="+919800000010"
              {...register('phone')}
              error={Boolean(formState.errors.phone)}
              helperText={formState.errors.phone?.message}
            />
            {create.isError && toApiError(create.error).status !== 422 && toApiError(create.error).status !== 409 && (
              <Alert severity="error">{describeError(create.error)}</Alert>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={close}>Cancel</Button>
          <Button
            type="submit"
            variant="contained"
            disabled={create.isPending}
            startIcon={create.isPending ? <CircularProgress size={16} color="inherit" /> : undefined}
          >
            Create user
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}

export function TempPasswordDialog({
  value,
  onClose,
}: {
  value: { email: string; password: string } | null;
  onClose: () => void;
}) {
  const [copied, setCopied] = useState(false);
  return (
    <Dialog open={value !== null} onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>Temporary password</DialogTitle>
      <DialogContent>
        <Alert severity="warning" sx={{ mb: 2 }}>
          <AlertTitle>Shown only once</AlertTitle>
          Share it securely with {value?.email}. They must change it when they first sign in.
        </Alert>
        <TextField
          value={value?.password ?? ''}
          label="Temporary password"
          slotProps={{
            htmlInput: { readOnly: true, style: { fontFamily: 'monospace', fontSize: 18 } },
            input: {
              endAdornment: (
                <InputAdornment position="end">
                  <Tooltip title={copied ? 'Copied' : 'Copy'}>
                    <IconButton
                      aria-label="Copy password"
                      onClick={async () => {
                        await navigator.clipboard?.writeText(value?.password ?? '');
                        setCopied(true);
                      }}
                    >
                      <ContentCopyIcon />
                    </IconButton>
                  </Tooltip>
                </InputAdornment>
              ),
            },
          }}
        />
      </DialogContent>
      <DialogActions>
        <Button
          variant="contained"
          onClick={() => {
            setCopied(false);
            onClose();
          }}
        >
          Done
        </Button>
      </DialogActions>
    </Dialog>
  );
}

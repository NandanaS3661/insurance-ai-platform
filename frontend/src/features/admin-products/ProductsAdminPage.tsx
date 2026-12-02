// AD-05 Product management (SDD §8.8): table with status filter, create dialog, activate/deactivate, delete,
// open the editor for the draft or start a new version.
import AddIcon from '@mui/icons-material/Add';
import EditIcon from '@mui/icons-material/Edit';
import MoreVertIcon from '@mui/icons-material/MoreVert';
import SearchIcon from '@mui/icons-material/Search';
import { zodResolver } from '@hookform/resolvers/zod';
import {
  Alert,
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
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Typography,
} from '@mui/material';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { z } from 'zod';
import { PageHeader } from '../../components/data/PageHeader';
import { StatusChip } from '../../components/data/StatusChip';
import { ConfirmDialog } from '../../components/feedback/ConfirmDialog';
import { EmptyState } from '../../components/feedback/EmptyState';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { LINE_META } from '../../components/products/lineMeta';
import { useDebounced } from '../../hooks/useDebounced';
import { useToast } from '../../hooks/useToast';
import { describeError, toApiError } from '../../services/errors';
import { newIdempotencyKey } from '../../services/http';
import {
  createProduct,
  deleteProduct,
  listProducts,
  listVersions,
  newDraft,
  setProductStatus,
} from '../../services/products';
import type { ProductLine, ProductStatus, ProductSummary } from '../../types/products';
import { formatDate } from '../../utils/format';

export function ProductsAdminPage() {
  const [status, setStatus] = useState<ProductStatus | ''>('');
  const [search, setSearch] = useState('');
  const [creating, setCreating] = useState(false);
  const [menu, setMenu] = useState<{ anchor: HTMLElement; product: ProductSummary } | null>(null);
  const [action, setAction] = useState<{ kind: 'activate' | 'deactivate' | 'delete'; product: ProductSummary } | null>(
    null,
  );
  const [params] = useSearchParams();
  const focus = params.get('focus');
  const q = useDebounced(search.trim(), 400);
  const navigate = useNavigate();
  const notify = useToast();
  const queryClient = useQueryClient();

  const products = useQuery({
    queryKey: ['products', 'admin', status, q.length >= 2 ? q : ''],
    queryFn: () => listProducts({ status, q: q.length >= 2 ? q : '', page_size: 100, sort: 'name' }),
    placeholderData: keepPreviousData,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['products'] });

  /** Open the editor on the draft, creating one from the published version if needed (PR-13). */
  const edit = useMutation({
    mutationFn: async (p: ProductSummary) => {
      const versions = await listVersions(p.id);
      const draft = versions.find((v) => v.status === 'DRAFT');
      if (draft) return draft.id;
      const created = await newDraft(p.id, newIdempotencyKey());
      notify(`Draft version ${created.version_no} created from the published version`, 'info');
      return created.id;
    },
    onSuccess: (versionId, p) => navigate(`/admin/products/${p.id}/versions/${versionId}`),
  });

  const open = async (p: ProductSummary) => {
    const versions = await listVersions(p.id);
    const target =
      versions.find((v) => v.status === 'DRAFT') ?? versions.find((v) => v.status === 'PUBLISHED') ?? versions[0];
    if (target) navigate(`/admin/products/${p.id}/versions/${target.id}`);
  };

  return (
    <>
      <PageHeader
        title="Products"
        subtitle="Configure cover, pricing rules and eligibility. Published versions are locked; edit a draft and publish it."
        actions={
          <Button variant="contained" startIcon={<AddIcon />} onClick={() => setCreating(true)}>
            New product
          </Button>
        }
      />
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} sx={{ mb: 2, alignItems: { md: 'center' } }}>
        <Tabs value={status} onChange={(_, v: ProductStatus | '') => setStatus(v)}>
          <Tab value="" label="All" />
          <Tab value="ACTIVE" label="Active" />
          <Tab value="DRAFT" label="Draft" />
          <Tab value="INACTIVE" label="Inactive" />
        </Tabs>
        <TextField
          placeholder="Search name or code"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          size="small"
          slotProps={{
            input: {
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon />
                </InputAdornment>
              ),
            },
            htmlInput: { 'aria-label': 'Search products' },
          }}
          sx={{ maxWidth: { md: 300 }, ml: { md: 'auto' } }}
        />
      </Stack>
      {products.isError && <ErrorAlert error={products.error} onRetry={() => products.refetch()} />}
      {edit.isError && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {describeError(edit.error)}
        </Alert>
      )}
      {products.data?.items.length === 0 ? (
        <EmptyState
          title="No products here"
          description="Create a product, configure its first version and publish it."
          action={
            <Button variant="contained" onClick={() => setCreating(true)}>
              New product
            </Button>
          }
        />
      ) : (
        <Card>
          <TableContainer>
            <Table>
              <TableHead>
                <TableRow>
                  <TableCell>Product</TableCell>
                  <TableCell>Line</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell>Live version</TableCell>
                  <TableCell sx={{ display: { xs: 'none', lg: 'table-cell' } }}>Created</TableCell>
                  <TableCell align="right">Actions</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {products.isPending && (
                  <TableRow>
                    <TableCell colSpan={6} align="center" sx={{ py: 6 }}>
                      <CircularProgress aria-label="Loading products" />
                    </TableCell>
                  </TableRow>
                )}
                {products.data?.items.map((p) => (
                  <TableRow
                    key={p.id}
                    hover
                    selected={p.id === focus}
                    sx={{ cursor: 'pointer' }}
                    onClick={() => void open(p)}
                  >
                    <TableCell>
                      <Typography sx={{ fontWeight: 600 }}>{p.name}</Typography>
                      <Typography variant="body2" color="text.secondary">
                        {p.code}
                      </Typography>
                    </TableCell>
                    <TableCell>
                      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', color: LINE_META[p.line].color }}>
                        {LINE_META[p.line].icon}
                        <span>{LINE_META[p.line].label}</span>
                      </Stack>
                    </TableCell>
                    <TableCell>
                      <StatusChip status={p.status} />
                    </TableCell>
                    <TableCell>{p.current_version ? `v${p.current_version.version_no}` : '—'}</TableCell>
                    <TableCell sx={{ display: { xs: 'none', lg: 'table-cell' } }}>{formatDate(p.created_at)}</TableCell>
                    <TableCell align="right" onClick={(e) => e.stopPropagation()}>
                      <Button
                        size="small"
                        startIcon={
                          edit.isPending && edit.variables?.id === p.id ? <CircularProgress size={14} /> : <EditIcon />
                        }
                        onClick={() => edit.mutate(p)}
                        disabled={edit.isPending}
                      >
                        Edit
                      </Button>
                      <IconButton
                        aria-label={`More actions for ${p.name}`}
                        onClick={(e) => setMenu({ anchor: e.currentTarget, product: p })}
                      >
                        <MoreVertIcon />
                      </IconButton>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        </Card>
      )}

      <Menu anchorEl={menu?.anchor} open={menu !== null} onClose={() => setMenu(null)}>
        {menu?.product.status !== 'ACTIVE' && (
          <MenuItem
            disabled={!menu?.product.current_version}
            onClick={() => {
              setAction({ kind: 'activate', product: menu!.product });
              setMenu(null);
            }}
          >
            Activate{!menu?.product.current_version && ' (publish a version first)'}
          </MenuItem>
        )}
        {menu?.product.status === 'ACTIVE' && (
          <MenuItem
            onClick={() => {
              setAction({ kind: 'deactivate', product: menu.product });
              setMenu(null);
            }}
          >
            Deactivate
          </MenuItem>
        )}
        {menu && !menu.product.current_version && (
          <MenuItem
            sx={{ color: 'error.main' }}
            onClick={() => {
              setAction({ kind: 'delete', product: menu.product });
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
          title={`${action.kind === 'activate' ? 'Activate' : action.kind === 'deactivate' ? 'Deactivate' : 'Delete'} ${action.product.name}?`}
          message={
            action.kind === 'activate'
              ? 'Customers will be able to see it and get quotes.'
              : action.kind === 'deactivate'
                ? 'It disappears from the catalogue and no new quotes can be made. Existing quotes and policies are unaffected.'
                : 'This product was never published and will be removed.'
          }
          confirmLabel={
            action.kind === 'activate' ? 'Activate' : action.kind === 'deactivate' ? 'Deactivate' : 'Delete'
          }
          danger={action.kind !== 'activate'}
          reason={action.kind === 'deactivate' ? { label: 'Reason', min: 5, max: 300 } : false}
          onClose={() => setAction(null)}
          onConfirm={async (reason) => {
            const p = action.product;
            if (action.kind === 'delete') await deleteProduct(p.id, p.version ?? 1);
            else
              await setProductStatus(
                p.id,
                action.kind === 'activate' ? 'ACTIVE' : 'INACTIVE',
                p.version ?? 1,
                reason || undefined,
              );
            notify(`${p.name} ${action.kind === 'delete' ? 'deleted' : action.kind + 'd'}`);
            await refresh();
          }}
        />
      )}
      <CreateProductDialog
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={(productId, versionId) => {
          void refresh();
          navigate(`/admin/products/${productId}/versions/${versionId}`);
        }}
      />
    </>
  );
}

const schema = z.object({
  code: z
    .string()
    .trim()
    .toUpperCase()
    .regex(/^[A-Z0-9][A-Z0-9-]{2,29}$/, '3–30 capital letters, digits or hyphens'),
  name: z.string().trim().min(3, 'At least 3 characters').max(120),
  line: z.enum(['HEALTH', 'LIFE', 'MOTOR', 'HOME']),
  short_description: z.string().trim().min(10, 'At least 10 characters').max(500),
  currency: z
    .string()
    .trim()
    .toUpperCase()
    .regex(/^[A-Z]{3}$/, 'Three-letter code, e.g. INR'),
});
type Values = z.infer<typeof schema>;

function CreateProductDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (p: string, v: string) => void;
}) {
  const [key, setKey] = useState(newIdempotencyKey);
  const { register, handleSubmit, formState, reset, setError } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { code: '', name: '', line: 'HEALTH', short_description: '', currency: 'INR' },
  });
  const create = useMutation({
    mutationFn: (v: Values) => createProduct({ ...v, line: v.line as ProductLine }, key),
    onSuccess: (res) => {
      reset();
      setKey(newIdempotencyKey());
      onClose();
      onCreated(res.product.id, res.draft_version.id);
    },
    onError: (e) => {
      const err = toApiError(e);
      if (err.code === 'PRODUCT_CODE_EXISTS') setError('code', { message: 'A product with this code already exists' });
    },
  });
  return (
    <Dialog open={open} onClose={() => !create.isPending && onClose()} fullWidth maxWidth="sm">
      <form noValidate onSubmit={handleSubmit((v) => create.mutate(v))}>
        <DialogTitle>New product</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            <Stack direction="row" spacing={2}>
              <TextField
                label="Code"
                required
                autoFocus
                placeholder="HLTH-PLUS"
                {...register('code')}
                error={Boolean(formState.errors.code)}
                helperText={formState.errors.code?.message ?? 'Cannot be changed later'}
              />
              <TextField select label="Line" defaultValue="HEALTH" {...register('line')} sx={{ width: 180 }}>
                {(Object.keys(LINE_META) as ProductLine[]).map((l) => (
                  <MenuItem key={l} value={l}>
                    {LINE_META[l].label}
                  </MenuItem>
                ))}
              </TextField>
            </Stack>
            <TextField
              label="Name"
              required
              {...register('name')}
              error={Boolean(formState.errors.name)}
              helperText={formState.errors.name?.message}
            />
            <TextField
              label="Short description"
              required
              multiline
              minRows={2}
              {...register('short_description')}
              error={Boolean(formState.errors.short_description)}
              helperText={formState.errors.short_description?.message}
            />
            <TextField
              label="Currency"
              {...register('currency')}
              error={Boolean(formState.errors.currency)}
              helperText={formState.errors.currency?.message}
              sx={{ width: 160 }}
            />
            {create.isError && toApiError(create.error).code !== 'PRODUCT_CODE_EXISTS' && (
              <Alert severity="error">{describeError(create.error)}</Alert>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={onClose} disabled={create.isPending}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant="contained"
            disabled={create.isPending}
            startIcon={create.isPending ? <CircularProgress size={16} color="inherit" /> : undefined}
          >
            Create and configure
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}

// AD-12 Audit logs (SDD §8.8): per-service audit endpoints. Services that are not built yet are listed but disabled.
import { Card, CardContent, MenuItem, Pagination, Skeleton, Stack, TextField } from '@mui/material';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { AuditTimeline } from '../../components/data/AuditTimeline';
import { PageHeader } from '../../components/data/PageHeader';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { useDebounced } from '../../hooks/useDebounced';
import { listAudit, type AuditService } from '../../services/users';

const SERVICES: { value: AuditService | string; label: string; ready: boolean }[] = [
  { value: 'users', label: 'Identity and users', ready: true },
  { value: 'products', label: 'Products and quotes', ready: true },
  { value: 'applications', label: 'Applications (coming soon)', ready: false },
  { value: 'agents', label: 'Agents (coming soon)', ready: false },
  { value: 'policies', label: 'Policies and claims (coming soon)', ready: false },
  { value: 'ai', label: 'AI assistance (coming soon)', ready: false },
];
const PAGE_SIZE = 20;

export function AuditPage() {
  const [service, setService] = useState<AuditService>('users');
  const [action, setAction] = useState('');
  const [entity, setEntity] = useState('');
  const [page, setPage] = useState(1);
  const a = useDebounced(action.trim().toUpperCase(), 400);
  const e = useDebounced(entity.trim(), 400);
  const entityId = /^[0-9a-f-]{36}$/i.test(e) ? e : '';
  const audit = useQuery({
    queryKey: ['audit', service, a, entityId, page],
    queryFn: () =>
      listAudit(service, { action: a || undefined, entity_id: entityId || undefined, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
  const pages = audit.data ? Math.max(1, Math.ceil(audit.data.total / PAGE_SIZE)) : 1;
  return (
    <>
      <PageHeader title="Audit log" subtitle="Who changed what, and when. Records cannot be edited or deleted." />
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} sx={{ mb: 2 }}>
        <TextField
          select
          label="Service"
          value={service}
          onChange={(ev) => {
            setService(ev.target.value as AuditService);
            setPage(1);
          }}
          sx={{ minWidth: 260 }}
        >
          {SERVICES.map((s) => (
            <MenuItem key={s.value} value={s.value} disabled={!s.ready}>
              {s.label}
            </MenuItem>
          ))}
        </TextField>
        <TextField
          label="Action"
          placeholder="e.g. USER_CREATED"
          value={action}
          onChange={(ev) => {
            setAction(ev.target.value);
            setPage(1);
          }}
        />
        <TextField
          label="Entity id"
          placeholder="UUID"
          value={entity}
          onChange={(ev) => {
            setEntity(ev.target.value);
            setPage(1);
          }}
          error={entity.trim() !== '' && !entityId}
          helperText={entity.trim() !== '' && !entityId ? 'Paste a full id' : ' '}
        />
      </Stack>
      {audit.isError && <ErrorAlert error={audit.error} onRetry={() => audit.refetch()} />}
      <Card>
        <CardContent sx={{ opacity: audit.isPlaceholderData ? 0.6 : 1 }}>
          {audit.isPending ? (
            <Skeleton variant="rounded" height={240} />
          ) : (
            <AuditTimeline events={audit.data?.items ?? []} />
          )}
        </CardContent>
      </Card>
      {pages > 1 && (
        <Stack sx={{ alignItems: 'center', mt: 3 }}>
          <Pagination count={pages} page={page} onChange={(_, p) => setPage(p)} color="primary" />
        </Stack>
      )}
    </>
  );
}

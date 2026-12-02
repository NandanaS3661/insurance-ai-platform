// Admin: AI knowledge base (RAG add-on) — documents and ingestion status, uploads and versions, failed jobs,
// retrieval testing ("what would a client see?") and the question log with feedback.
import CloudUploadIcon from '@mui/icons-material/CloudUpload';
import ErrorOutlineIcon from '@mui/icons-material/ErrorOutlineOutlined';
import MoreVertIcon from '@mui/icons-material/MoreVert';
import RefreshIcon from '@mui/icons-material/Refresh';
import SearchIcon from '@mui/icons-material/Search';
import ThumbDownOffAltIcon from '@mui/icons-material/ThumbDownOffAlt';
import ThumbUpOffAltIcon from '@mui/icons-material/ThumbUpOffAlt';
import {
  Alert,
  AlertTitle,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Grid,
  IconButton,
  LinearProgress,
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
  Tooltip,
  Typography,
} from '@mui/material';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { PageHeader } from '../../components/data/PageHeader';
import { StatCard } from '../../components/data/StatCard';
import { ConfirmDialog } from '../../components/feedback/ConfirmDialog';
import { EmptyState } from '../../components/feedback/EmptyState';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { useToast } from '../../hooks/useToast';
import { describeError } from '../../services/errors';
import {
  archiveKbDocument,
  getKbDocument,
  kbQueries,
  kbStats,
  listKbDocuments,
  reindexKnowledge,
  reprocessKbVersion,
  searchKnowledge,
  uploadKbDocument,
  uploadKbVersion,
} from '../../services/knowledge';
import { listProducts } from '../../services/products';
import type { Role } from '../../types/api';
import type { Audience, DocType, IngestionStatus, KbDocument } from '../../types/knowledge';
import { formatDateTime, humanize } from '../../utils/format';

const DOC_TYPES: DocType[] = [
  'POLICY_WORDING',
  'PRODUCT_BROCHURE',
  'CLAIMS_GUIDE',
  'APPLICATION_GUIDE',
  'UNDERWRITING_GUIDE',
  'FAQ',
  'SOP',
  'OTHER',
];
const AUDIENCE_HELP: Record<Audience, string> = {
  PUBLIC: 'Clients, agents and admins',
  STAFF: 'Agents and admins only',
  ADMIN: 'Admins only',
};
const STATUS_COLOUR: Record<IngestionStatus, 'default' | 'info' | 'success' | 'error' | 'warning'> = {
  PENDING: 'info',
  PROCESSING: 'info',
  READY: 'success',
  FAILED: 'error',
  SUPERSEDED: 'default',
};
const ACCEPT = '.pdf,.docx,.txt,.md';

function IngestionChip({ status }: { status: IngestionStatus }) {
  const busy = status === 'PENDING' || status === 'PROCESSING';
  return (
    <Chip
      size="small"
      color={STATUS_COLOUR[status]}
      variant={status === 'SUPERSEDED' ? 'outlined' : 'filled'}
      icon={busy ? <CircularProgress size={12} color="inherit" /> : undefined}
      label={humanize(status)}
      sx={{ fontWeight: 600 }}
    />
  );
}

export function KnowledgeBasePage() {
  const [tab, setTab] = useState<'documents' | 'search' | 'questions'>('documents');
  const stats = useQuery({ queryKey: ['knowledge', 'stats'], queryFn: kbStats, refetchInterval: 15_000 });
  const s = stats.data;
  return (
    <>
      <PageHeader
        title="AI knowledge base"
        subtitle="Documents the assistant answers from. Each answer cites them; audience controls who can see each one."
      />
      {s?.embedding.degraded && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          <AlertTitle>Basic search mode</AlertTitle>
          The local embedding model could not be loaded, so search relies on keywords. Check the service has internet
          access on first start, then restart it and choose “Re-index”.
        </Alert>
      )}
      {s && !s.llm.configured && (
        <Alert severity="info" sx={{ mb: 2 }}>
          No AI model is configured (API key or provider settings): the assistant shows the most relevant passages
          instead of written answers. Add ANTHROPIC_API_KEY to the .env file and restart the service to enable answers.
        </Alert>
      )}
      <Grid container spacing={2} sx={{ mb: 3 }}>
        <Grid size={{ xs: 6, md: 3 }}>
          <StatCard label="Documents" value={s?.documents_active} hint={s && `${s.chunks} searchable passages`} />
        </Grid>
        <Grid size={{ xs: 6, md: 3 }}>
          <StatCard
            label="Failed ingestions"
            value={s?.versions_by_status.FAILED}
            accent={s?.versions_by_status.FAILED ? 'error.main' : 'success.main'}
            hint={s && `${s.versions_by_status.PENDING + s.versions_by_status.PROCESSING} in progress`}
          />
        </Grid>
        <Grid size={{ xs: 6, md: 3 }}>
          <StatCard
            label="Questions (30 days)"
            value={s ? Object.values(s.queries_last_30_days.by_outcome).reduce((a, b) => a + (b ?? 0), 0) : undefined}
            accent="secondary.main"
            hint={
              s?.queries_last_30_days.avg_total_ms
                ? `avg ${Math.round(s.queries_last_30_days.avg_total_ms)} ms`
                : undefined
            }
          />
        </Grid>
        <Grid size={{ xs: 6, md: 3 }}>
          <StatCard
            label="Helpful answers"
            value={s?.queries_last_30_days.feedback.UP}
            accent="#7c3aed"
            hint={s && `${s.queries_last_30_days.feedback.DOWN} marked not helpful`}
          />
        </Grid>
      </Grid>
      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}>
        <Tab value="documents" label="Documents" />
        <Tab value="search" label="Test retrieval" />
        <Tab value="questions" label="Questions and feedback" />
      </Tabs>
      {stats.isError && <ErrorAlert error={stats.error} onRetry={() => stats.refetch()} title="Knowledge service" />}
      {tab === 'documents' && (
        <DocumentsTab embeddingModel={s?.embedding.model} needsReindex={s?.embedding.chunks_needing_reindex ?? 0} />
      )}
      {tab === 'search' && <SearchTab />}
      {tab === 'questions' && <QuestionsTab />}
    </>
  );
}

// ---- documents ----------------------------------------------------------------------------------
function DocumentsTab({ embeddingModel, needsReindex }: { embeddingModel?: string; needsReindex: number }) {
  const [uploading, setUploading] = useState(false);
  const [menu, setMenu] = useState<{ anchor: HTMLElement; doc: KbDocument } | null>(null);
  const [archive, setArchive] = useState<KbDocument | null>(null);
  const [detail, setDetail] = useState<string | null>(null);
  const versionInput = useRef<HTMLInputElement>(null);
  const [versionFor, setVersionFor] = useState<KbDocument | null>(null);
  const queryClient = useQueryClient();
  const notify = useToast();
  const docs = useQuery({
    queryKey: ['knowledge', 'documents'],
    queryFn: () => listKbDocuments(),
    // Poll while anything is still being processed.
    refetchInterval: (q) =>
      q.state.data?.items.some((d) => d.latest_version && ['PENDING', 'PROCESSING'].includes(d.latest_version.status))
        ? 2000
        : false,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['knowledge'] });
  const reprocess = useMutation({
    mutationFn: (d: KbDocument) => reprocessKbVersion(d.id, d.latest_version!.id),
    onSuccess: () => {
      notify('Reprocessing started', 'info');
      void refresh();
    },
  });
  const newVersion = useMutation({
    mutationFn: ({ doc, file }: { doc: KbDocument; file: File }) => uploadKbVersion(doc.id, file),
    onSuccess: (v) => {
      notify(`Version ${v.version_no} uploaded — the previous version keeps answering until it is ready`, 'info');
      void refresh();
    },
  });
  const reindex = useMutation({ mutationFn: reindexKnowledge, onSuccess: () => notify('Re-indexing started', 'info') });

  return (
    <>
      <Stack direction="row" spacing={1} sx={{ mb: 2, alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
        <Button variant="contained" startIcon={<CloudUploadIcon />} onClick={() => setUploading(true)}>
          Upload document
        </Button>
        <Tooltip title="Re-embed every passage with the active embedding model (needed after changing the model)">
          <span>
            <Button startIcon={<RefreshIcon />} onClick={() => reindex.mutate()} disabled={reindex.isPending}>
              Re-index{needsReindex ? ` (${needsReindex} outdated)` : ''}
            </Button>
          </span>
        </Tooltip>
        <Typography variant="caption" color="text.secondary" sx={{ ml: 'auto' }}>
          Embedding model: {embeddingModel ?? '…'}
        </Typography>
      </Stack>
      {(reprocess.isError || newVersion.isError) && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {describeError(reprocess.error ?? newVersion.error)}
        </Alert>
      )}
      {docs.isError && <ErrorAlert error={docs.error} onRetry={() => docs.refetch()} />}
      {docs.data?.items.length === 0 ? (
        <EmptyState
          title="No documents yet"
          description="Upload policy wordings, brochures, claim guides or FAQs (PDF, Word, text or Markdown)."
          action={
            <Button variant="contained" onClick={() => setUploading(true)}>
              Upload document
            </Button>
          }
        />
      ) : (
        <Card>
          {docs.isFetching && <LinearProgress sx={{ height: 2 }} />}
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Document</TableCell>
                  <TableCell>Type</TableCell>
                  <TableCell>Audience</TableCell>
                  <TableCell>Latest version</TableCell>
                  <TableCell>Passages</TableCell>
                  <TableCell sx={{ display: { xs: 'none', lg: 'table-cell' } }}>Updated</TableCell>
                  <TableCell align="right">Actions</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {docs.isPending && (
                  <TableRow>
                    <TableCell colSpan={7} align="center" sx={{ py: 5 }}>
                      <CircularProgress aria-label="Loading documents" />
                    </TableCell>
                  </TableRow>
                )}
                {docs.data?.items.map((d) => {
                  const v = d.latest_version;
                  return (
                    <TableRow key={d.id} hover sx={{ cursor: 'pointer' }} onClick={() => setDetail(d.id)}>
                      <TableCell>
                        <Typography sx={{ fontWeight: 600 }}>{d.title}</Typography>
                        <Typography variant="caption" color="text.secondary">
                          {v?.file_name}
                        </Typography>
                      </TableCell>
                      <TableCell>{humanize(d.doc_type)}</TableCell>
                      <TableCell>
                        <Tooltip title={AUDIENCE_HELP[d.audience]}>
                          <Chip size="small" variant="outlined" label={humanize(d.audience)} />
                        </Tooltip>
                      </TableCell>
                      <TableCell>
                        {v && (
                          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                            <Typography variant="body2">v{v.version_no}</Typography>
                            <IngestionChip status={v.status} />
                            {v.status === 'FAILED' && (
                              <Tooltip title={v.error_message ?? ''}>
                                <ErrorOutlineIcon
                                  color="error"
                                  fontSize="small"
                                  aria-label={v.error_message ?? 'Failed'}
                                />
                              </Tooltip>
                            )}
                          </Stack>
                        )}
                      </TableCell>
                      <TableCell>{v?.chunk_count ?? '—'}</TableCell>
                      <TableCell sx={{ display: { xs: 'none', lg: 'table-cell' } }}>
                        {formatDateTime(d.updated_at)}
                      </TableCell>
                      <TableCell align="right" onClick={(e) => e.stopPropagation()}>
                        <IconButton
                          aria-label={`Actions for ${d.title}`}
                          onClick={(e) => setMenu({ anchor: e.currentTarget, doc: d })}
                        >
                          <MoreVertIcon />
                        </IconButton>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </TableContainer>
        </Card>
      )}
      <Menu anchorEl={menu?.anchor} open={menu !== null} onClose={() => setMenu(null)}>
        <MenuItem
          onClick={() => {
            setVersionFor(menu!.doc);
            setMenu(null);
            versionInput.current?.click();
          }}
        >
          Upload new version
        </MenuItem>
        {menu?.doc.latest_version?.status === 'FAILED' && (
          <MenuItem
            onClick={() => {
              reprocess.mutate(menu.doc);
              setMenu(null);
            }}
          >
            Retry processing
          </MenuItem>
        )}
        <MenuItem
          sx={{ color: 'error.main' }}
          onClick={() => {
            setArchive(menu!.doc);
            setMenu(null);
          }}
        >
          Archive
        </MenuItem>
      </Menu>
      <input
        ref={versionInput}
        type="file"
        accept={ACCEPT}
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file && versionFor) newVersion.mutate({ doc: versionFor, file });
          e.target.value = '';
        }}
      />
      <UploadDialog open={uploading} onClose={() => setUploading(false)} onUploaded={() => void refresh()} />
      <DocumentDialog id={detail} onClose={() => setDetail(null)} />
      <ConfirmDialog
        open={archive !== null}
        title={`Archive “${archive?.title}”?`}
        message="It stops being used for answers immediately. Its passages and stored files are deleted; the record is kept for audit."
        confirmLabel="Archive"
        danger
        onClose={() => setArchive(null)}
        onConfirm={async () => {
          await archiveKbDocument(archive!.id, archive!.version);
          notify('Document archived');
          await refresh();
        }}
      />
    </>
  );
}

function UploadDialog({ open, onClose, onUploaded }: { open: boolean; onClose: () => void; onUploaded: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState('');
  const [docType, setDocType] = useState<DocType>('POLICY_WORDING');
  const [audience, setAudience] = useState<Audience>('PUBLIC');
  const [productId, setProductId] = useState('');
  const products = useQuery({
    queryKey: ['products', 'names-admin'],
    queryFn: () => listProducts({ page_size: 100 }),
    enabled: open,
  });
  const notify = useToast();
  const upload = useMutation({
    mutationFn: () =>
      uploadKbDocument({
        file: file!,
        title: title.trim(),
        doc_type: docType,
        audience,
        product_id: productId || null,
      }),
    onSuccess: () => {
      notify('Uploaded — processing has started', 'info');
      setFile(null);
      setTitle('');
      onUploaded();
      onClose();
    },
  });
  const tooBig = file !== null && file.size > 10 * 1024 * 1024;
  const valid = file !== null && !tooBig && title.trim().length >= 3;
  return (
    <Dialog open={open} onClose={() => !upload.isPending && onClose()} fullWidth maxWidth="sm">
      <DialogTitle>Upload document</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Button
            variant="outlined"
            component="label"
            startIcon={<CloudUploadIcon />}
            sx={{ justifyContent: 'flex-start' }}
          >
            {file ? file.name : 'Choose a PDF, Word, .txt or .md file (max 10 MB)'}
            <input
              hidden
              type="file"
              accept={ACCEPT}
              onChange={(e) => {
                const f = e.target.files?.[0] ?? null;
                setFile(f);
                if (f && !title) setTitle(f.name.replace(/\.[^.]+$/, '').replace(/[-_]+/g, ' '));
              }}
            />
          </Button>
          {tooBig && <Alert severity="error">The file is larger than 10 MB.</Alert>}
          <TextField
            label="Title"
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            helperText="Shown to users in citations"
          />
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
            <TextField
              select
              label="Type"
              value={docType}
              onChange={(e) => setDocType(e.target.value as DocType)}
              sx={{ flex: 1 }}
            >
              {DOC_TYPES.map((t) => (
                <MenuItem key={t} value={t}>
                  {humanize(t)}
                </MenuItem>
              ))}
            </TextField>
            <TextField
              select
              label="Who can see it"
              value={audience}
              onChange={(e) => setAudience(e.target.value as Audience)}
              sx={{ flex: 1 }}
              helperText={AUDIENCE_HELP[audience]}
            >
              {(Object.keys(AUDIENCE_HELP) as Audience[]).map((a) => (
                <MenuItem key={a} value={a}>
                  {humanize(a)}
                </MenuItem>
              ))}
            </TextField>
          </Stack>
          <TextField
            select
            label="Product (optional)"
            value={productId}
            onChange={(e) => setProductId(e.target.value)}
            helperText="Leave empty for documents that apply to all products"
          >
            <MenuItem value="">All products</MenuItem>
            {(products.data?.items ?? []).map((p) => (
              <MenuItem key={p.id} value={p.id}>
                {p.name}
              </MenuItem>
            ))}
          </TextField>
          {upload.isError && <Alert severity="error">{describeError(upload.error)}</Alert>}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={upload.isPending}>
          Cancel
        </Button>
        <Button
          variant="contained"
          onClick={() => upload.mutate()}
          disabled={!valid || upload.isPending}
          startIcon={upload.isPending ? <CircularProgress size={16} color="inherit" /> : undefined}
        >
          Upload
        </Button>
      </DialogActions>
    </Dialog>
  );
}

function DocumentDialog({ id, onClose }: { id: string | null; onClose: () => void }) {
  const doc = useQuery({
    queryKey: ['knowledge', 'document', id],
    queryFn: () => getKbDocument(id!),
    enabled: id !== null,
  });
  return (
    <Dialog open={id !== null} onClose={onClose} fullWidth maxWidth="md">
      <DialogTitle>{doc.data?.title ?? 'Document'}</DialogTitle>
      <DialogContent dividers>
        {doc.isPending && <LinearProgress />}
        {doc.data && (
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Version</TableCell>
                <TableCell>File</TableCell>
                <TableCell>Status</TableCell>
                <TableCell>Pages / passages</TableCell>
                <TableCell>Processed</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {doc.data.versions?.map((v) => (
                <TableRow key={v.id} selected={v.id === doc.data.current_version_id}>
                  <TableCell>
                    v{v.version_no}
                    {v.id === doc.data.current_version_id ? ' (live)' : ''}
                  </TableCell>
                  <TableCell>{v.file_name}</TableCell>
                  <TableCell>
                    <IngestionChip status={v.status} />
                    {v.error_message && (
                      <Typography variant="caption" color="error" component="div">
                        {v.error_message}
                      </Typography>
                    )}
                  </TableCell>
                  <TableCell>
                    {v.page_count ?? '—'} / {v.chunk_count ?? '—'}
                  </TableCell>
                  <TableCell>{formatDateTime(v.processed_at)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Close</Button>
      </DialogActions>
    </Dialog>
  );
}

// ---- retrieval testing --------------------------------------------------------------------------
function SearchTab() {
  const [query, setQuery] = useState('');
  const [asRole, setAsRole] = useState<Role>('CLIENT');
  const search = useMutation({ mutationFn: () => searchKnowledge(query.trim(), asRole) });
  return (
    <Card>
      <CardContent>
        <Typography color="text.secondary" sx={{ mb: 2 }}>
          See exactly which passages the assistant would use for a question, as a given role. No AI model is called.
        </Typography>
        <Stack
          direction={{ xs: 'column', md: 'row' }}
          spacing={2}
          component="form"
          onSubmit={(e) => {
            e.preventDefault();
            if (query.trim().length >= 3) search.mutate();
          }}
        >
          <TextField label="Question" value={query} onChange={(e) => setQuery(e.target.value)} sx={{ flex: 1 }} />
          <TextField
            select
            label="Search as"
            value={asRole}
            onChange={(e) => setAsRole(e.target.value as Role)}
            sx={{ width: { md: 160 } }}
          >
            {(['CLIENT', 'AGENT', 'ADMIN'] as const).map((r) => (
              <MenuItem key={r} value={r}>
                {humanize(r)}
              </MenuItem>
            ))}
          </TextField>
          <Button
            type="submit"
            variant="contained"
            startIcon={<SearchIcon />}
            disabled={query.trim().length < 3 || search.isPending}
          >
            Search
          </Button>
        </Stack>
        {search.isError && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {describeError(search.error)}
          </Alert>
        )}
        {search.data && (
          <Box sx={{ mt: 3 }}>
            <Typography variant="caption" color="text.secondary">
              {search.data.items.length} passage(s) · {search.data.elapsed_ms} ms · {search.data.embedding_model}
            </Typography>
            {search.data.items.length === 0 && (
              <Alert severity="info" sx={{ mt: 1 }}>
                Nothing relevant — the assistant would say it could not find this.
              </Alert>
            )}
            <Stack spacing={1.5} sx={{ mt: 1 }}>
              {search.data.items.map((h, i) => (
                <Card key={h.chunk_id} variant="outlined">
                  <CardContent sx={{ py: 1.5 }}>
                    <Stack
                      direction="row"
                      spacing={1}
                      sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.5, mb: 0.5 }}
                    >
                      <Typography sx={{ fontWeight: 700 }}>
                        {i + 1}. {h.document_title}
                      </Typography>
                      {h.section && <Chip size="small" label={h.section} />}
                      <Chip size="small" variant="outlined" label={humanize(h.audience)} />
                      <Chip size="small" variant="outlined" label={`semantic ${h.vector_score?.toFixed(2) ?? '—'}`} />
                      <Chip size="small" variant="outlined" label={`keyword ${h.keyword_score?.toFixed(2) ?? '—'}`} />
                    </Stack>
                    <Typography variant="body2" color="text.secondary">
                      {h.excerpt}
                    </Typography>
                  </CardContent>
                </Card>
              ))}
            </Stack>
          </Box>
        )}
      </CardContent>
    </Card>
  );
}

// ---- question log -------------------------------------------------------------------------------
function QuestionsTab() {
  const [outcome, setOutcome] = useState('');
  const [feedback, setFeedback] = useState('');
  const queries = useQuery({
    queryKey: ['knowledge', 'queries', outcome, feedback],
    queryFn: () => kbQueries({ outcome, feedback }),
  });
  return (
    <Card>
      <CardContent>
        <Stack direction="row" spacing={2} sx={{ mb: 2 }}>
          <TextField
            select
            size="small"
            label="Outcome"
            value={outcome}
            onChange={(e) => setOutcome(e.target.value)}
            sx={{ width: 220 }}
          >
            <MenuItem value="">All</MenuItem>
            {['ANSWERED', 'INSUFFICIENT_CONTEXT', 'EXTRACTIVE', 'FALLBACK'].map((o) => (
              <MenuItem key={o} value={o}>
                {humanize(o)}
              </MenuItem>
            ))}
          </TextField>
          <TextField
            select
            size="small"
            label="Feedback"
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            sx={{ width: 160 }}
          >
            <MenuItem value="">All</MenuItem>
            <MenuItem value="UP">Helpful</MenuItem>
            <MenuItem value="DOWN">Not helpful</MenuItem>
          </TextField>
        </Stack>
        <Typography variant="caption" color="text.secondary">
          Questions are stored with personal details masked and deleted after 90 days.
        </Typography>
        {queries.isError && <ErrorAlert error={queries.error} onRetry={() => queries.refetch()} />}
        <TableContainer sx={{ mt: 1 }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>When</TableCell>
                <TableCell>Role</TableCell>
                <TableCell>Question</TableCell>
                <TableCell>Outcome</TableCell>
                <TableCell>Time</TableCell>
                <TableCell>Tokens</TableCell>
                <TableCell>Flags</TableCell>
                <TableCell>Feedback</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {queries.data?.items.map((q) => (
                <TableRow key={q.id}>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>{formatDateTime(q.created_at)}</TableCell>
                  <TableCell>{humanize(q.user_role)}</TableCell>
                  <TableCell sx={{ maxWidth: 320 }}>{q.question}</TableCell>
                  <TableCell>
                    <Chip
                      size="small"
                      label={humanize(q.outcome)}
                      color={q.outcome === 'ANSWERED' ? 'success' : q.outcome === 'FALLBACK' ? 'warning' : 'default'}
                    />
                  </TableCell>
                  <TableCell>{q.total_ms} ms</TableCell>
                  <TableCell>{q.input_tokens != null ? `${q.input_tokens}/${q.output_tokens}` : '—'}</TableCell>
                  <TableCell>
                    {q.safety_flags.map((f) => (
                      <Chip
                        key={f}
                        size="small"
                        variant="outlined"
                        color="warning"
                        label={humanize(f)}
                        sx={{ m: 0.25 }}
                      />
                    ))}
                  </TableCell>
                  <TableCell>
                    {q.feedback === 'UP' && <ThumbUpOffAltIcon color="success" fontSize="small" aria-label="Helpful" />}
                    {q.feedback === 'DOWN' && (
                      <ThumbDownOffAltIcon color="error" fontSize="small" aria-label="Not helpful" />
                    )}
                  </TableCell>
                </TableRow>
              ))}
              {queries.data?.items.length === 0 && (
                <TableRow>
                  <TableCell colSpan={8} align="center" sx={{ py: 4, color: 'text.secondary' }}>
                    No questions yet.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </TableContainer>
      </CardContent>
    </Card>
  );
}

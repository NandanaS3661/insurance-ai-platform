// AD-06 Product editor (SDD §8.8): version header, tabs a–h, validate and publish.
import ArrowBackIcon from '@mui/icons-material/ArrowBack';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import ContentCopyIcon from '@mui/icons-material/ContentCopy';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import PublishIcon from '@mui/icons-material/Publish';
import ReportProblemIcon from '@mui/icons-material/ReportProblem';
import {
  Alert,
  AlertTitle,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  Chip,
  CircularProgress,
  FormControlLabel,
  Grid,
  MenuItem,
  Skeleton,
  Stack,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Typography,
} from '@mui/material';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { Link as RouterLink, useNavigate, useParams } from 'react-router-dom';
import { StatusChip } from '../../components/data/StatusChip';
import { ConfirmDialog } from '../../components/feedback/ConfirmDialog';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { PremiumBreakdownCard } from '../../components/products/PremiumBreakdownCard';
import { useToast } from '../../hooks/useToast';
import { describeError } from '../../services/errors';
import { newIdempotencyKey } from '../../services/http';
import {
  getProduct,
  getVersion,
  listVersions,
  newDraft,
  publishVersion,
  simulateVersion,
  validateVersion,
} from '../../services/products';
import type { SimulationRun, ValidationResult, VersionAdmin } from '../../types/products';
import { formatDate, formatDateTime } from '../../utils/format';
import { buildPricingInput, initialState, isDerived, type QuoteFormState } from '../quotes/quoteForm';
import { CoverageSelector, DobField, FactorField } from '../quotes/QuoteInputs';
import { CoveragesTab, DocumentsTab, EligibilityTab, FactorsTab, GeneralTab, PremiumRulesTab } from './EditorTabs';

const TABS = [
  'General',
  'Coverages',
  'Rating factors',
  'Premium rules',
  'Eligibility',
  'Documents',
  'Simulate',
  'Versions',
] as const;
type TabName = (typeof TABS)[number];

export function ProductEditorPage() {
  const { productId = '', versionId = '' } = useParams();
  const [tab, setTab] = useState<TabName>('General');
  const queryClient = useQueryClient();
  const notify = useToast();
  const product = useQuery({ queryKey: ['product', productId, 'admin'], queryFn: () => getProduct(productId) });
  const version = useQuery({
    queryKey: ['version', productId, versionId],
    queryFn: () => getVersion(productId, versionId),
  });
  const versions = useQuery({ queryKey: ['versions', productId], queryFn: () => listVersions(productId) });

  if (version.isPending || product.isPending) return <Skeleton variant="rounded" height={520} />;
  if (version.isError) return <ErrorAlert error={version.error} onRetry={() => version.refetch()} />;
  if (product.isError) return <ErrorAlert error={product.error} onRetry={() => product.refetch()} />;

  const v = version.data;
  const readOnly = v.status !== 'DRAFT';
  const onSaved = (saved: VersionAdmin, message: string) => {
    queryClient.setQueryData(['version', productId, versionId], saved);
    void queryClient.invalidateQueries({ queryKey: ['versions', productId] });
    notify(message);
  };
  const tabProps = { productId, version: v, readOnly, onSaved };

  return (
    <Stack spacing={3}>
      <Button
        component={RouterLink}
        to="/admin/products"
        startIcon={<ArrowBackIcon />}
        sx={{ alignSelf: 'flex-start' }}
      >
        Products
      </Button>
      <Header
        productId={productId}
        name={product.data.name}
        code={product.data.code}
        productStatus={product.data.status}
        version={v}
        hasDraft={Boolean(versions.data?.some((x) => x.status === 'DRAFT'))}
        draftId={versions.data?.find((x) => x.status === 'DRAFT')?.id}
      />
      {readOnly && (
        <Alert severity="info">
          Version {v.version_no} is {v.status.toLowerCase()} and can't be changed. Create a new draft from it to make
          changes.
        </Alert>
      )}
      <Card>
        <Tabs
          value={tab}
          onChange={(_, t: TabName) => setTab(t)}
          variant="scrollable"
          scrollButtons="auto"
          sx={{ borderBottom: 1, borderColor: 'divider', px: 1 }}
        >
          {TABS.map((t) => (
            <Tab key={t} value={t} label={<TabLabel name={t} v={v} />} />
          ))}
        </Tabs>
        <CardContent sx={{ p: { xs: 2, md: 3 } }}>
          {/* key = optimistic-lock version, so a tab re-reads the saved copy after each save */}
          {tab === 'General' && <GeneralTab key={v.version} {...tabProps} />}
          {tab === 'Coverages' && <CoveragesTab key={v.version} {...tabProps} />}
          {tab === 'Rating factors' && <FactorsTab key={v.version} {...tabProps} />}
          {tab === 'Premium rules' && <PremiumRulesTab key={v.version} {...tabProps} />}
          {tab === 'Eligibility' && <EligibilityTab key={v.version} {...tabProps} />}
          {tab === 'Documents' && <DocumentsTab key={v.version} {...tabProps} />}
          {tab === 'Simulate' && (
            <SimulateTab
              key={v.version}
              productId={productId}
              version={v}
              others={versions.data?.filter((x) => x.id !== v.id && x.status !== 'DRAFT') ?? []}
            />
          )}
          {tab === 'Versions' && <VersionsTab productId={productId} currentId={v.id} />}
        </CardContent>
      </Card>
    </Stack>
  );
}

function TabLabel({ name, v }: { name: TabName; v: VersionAdmin }) {
  const count: Partial<Record<TabName, number>> = {
    Coverages: v.coverages.length,
    'Rating factors': v.rating_factors.length,
    'Premium rules': v.premium_rules.length,
    Eligibility: v.eligibility_rules.length,
    Documents: v.required_documents.length,
  };
  const n = count[name];
  return (
    <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
      <span>{name}</span>
      {n !== undefined && <Chip size="small" label={n} sx={{ height: 20, fontSize: 12 }} />}
    </Stack>
  );
}

function Header(props: {
  productId: string;
  name: string;
  code: string;
  productStatus: string;
  version: VersionAdmin;
  hasDraft: boolean;
  draftId?: string;
}) {
  const { productId, version: v } = props;
  const queryClient = useQueryClient();
  const notify = useToast();
  const navigate = useNavigate();
  const [check, setCheck] = useState<ValidationResult | null>(null);
  const [allowNoDocs, setAllowNoDocs] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [publishKey] = useState(newIdempotencyKey);

  const validate = useMutation({
    mutationFn: () => validateVersion(productId, v.id, allowNoDocs),
    onSuccess: setCheck,
  });
  const draft = useMutation({
    mutationFn: () => newDraft(productId, newIdempotencyKey(), v.id),
    onSuccess: (d) => {
      notify(`Draft version ${d.version_no} created`);
      void queryClient.invalidateQueries({ queryKey: ['versions', productId] });
      navigate(`/admin/products/${productId}/versions/${d.id}`);
    },
  });

  return (
    <Card
      sx={{
        borderLeft: 6,
        borderColor: v.status === 'PUBLISHED' ? 'success.main' : v.status === 'DRAFT' ? 'primary.main' : 'grey.400',
      }}
    >
      <CardContent>
        <Stack
          direction={{ xs: 'column', md: 'row' }}
          spacing={2}
          sx={{ justifyContent: 'space-between', alignItems: { md: 'center' } }}
        >
          <Box>
            <Typography variant="h4" component="h1">
              {props.name}
            </Typography>
            <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mt: 1, flexWrap: 'wrap', rowGap: 1 }}>
              <Typography color="text.secondary">{props.code}</Typography>
              <Chip size="small" label={`Version ${v.version_no}`} />
              <StatusChip status={v.status} />
              <Typography variant="body2" color="text.secondary">
                Product is {props.productStatus.toLowerCase()}
                {v.published_at && ` · published ${formatDate(v.published_at)}`}
              </Typography>
            </Stack>
          </Box>
          <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1 }}>
            {v.status === 'DRAFT' ? (
              <>
                <Button
                  variant="outlined"
                  startIcon={validate.isPending ? <CircularProgress size={16} /> : <CheckCircleIcon />}
                  onClick={() => validate.mutate()}
                  disabled={validate.isPending}
                >
                  Check readiness
                </Button>
                <Button variant="contained" startIcon={<PublishIcon />} onClick={() => setConfirm(true)}>
                  Publish
                </Button>
              </>
            ) : props.hasDraft ? (
              <Button
                variant="outlined"
                component={RouterLink}
                to={`/admin/products/${productId}/versions/${props.draftId}`}
              >
                Open the draft
              </Button>
            ) : (
              <Button
                variant="contained"
                startIcon={draft.isPending ? <CircularProgress size={16} color="inherit" /> : <ContentCopyIcon />}
                onClick={() => draft.mutate()}
                disabled={draft.isPending}
              >
                New draft from this version
              </Button>
            )}
          </Stack>
        </Stack>
        {v.status === 'DRAFT' && (
          <FormControlLabel
            sx={{ mt: 1 }}
            control={<Checkbox size="small" checked={allowNoDocs} onChange={(e) => setAllowNoDocs(e.target.checked)} />}
            label={<Typography variant="body2">This product needs no documents</Typography>}
          />
        )}
        {draft.isError && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {describeError(draft.error)}
          </Alert>
        )}
        {validate.isError && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {describeError(validate.error)}
          </Alert>
        )}
        {check && (
          <Alert
            severity={check.ready_to_publish ? 'success' : 'warning'}
            icon={check.ready_to_publish ? <CheckCircleIcon /> : <ReportProblemIcon />}
            sx={{ mt: 2 }}
            onClose={() => setCheck(null)}
          >
            <AlertTitle>
              {check.ready_to_publish ? 'Ready to publish' : `${check.issues.length} thing(s) to fix before publishing`}
            </AlertTitle>
            {check.issues.length > 0 && (
              <Box component="ul" sx={{ m: 0, pl: 2 }}>
                {check.issues.map((i) => (
                  <li key={i.code + i.message}>{i.message}</li>
                ))}
              </Box>
            )}
          </Alert>
        )}
      </CardContent>
      <ConfirmDialog
        open={confirm}
        title={`Publish version ${v.version_no}?`}
        message={
          <>
            <Box component="ul" sx={{ pl: 2, my: 0 }}>
              <li>This version becomes the live price list for new quotes.</li>
              <li>The currently published version (if any) is retired. Quotes already made keep their price.</li>
              <li>The version is locked — later changes need a new draft.</li>
              {props.productStatus !== 'ACTIVE' && (
                <li>The product stays {props.productStatus.toLowerCase()} until you activate it.</li>
              )}
            </Box>
          </>
        }
        confirmLabel="Publish"
        onClose={() => setConfirm(false)}
        onConfirm={async () => {
          await publishVersion(productId, v.id, { version: v.version, allow_no_documents: allowNoDocs }, publishKey);
          notify(`Version ${v.version_no} published`);
          setCheck(null);
          await queryClient.invalidateQueries({ queryKey: ['version', productId] });
          await queryClient.invalidateQueries({ queryKey: ['versions', productId] });
          await queryClient.invalidateQueries({ queryKey: ['product', productId] });
          await queryClient.invalidateQueries({ queryKey: ['products'] });
        }}
      />
    </Card>
  );
}

// ---- AD-06g Simulate ----------------------------------------------------------------------------
function SimulateTab({
  productId,
  version,
  others,
}: {
  productId: string;
  version: VersionAdmin;
  others: { id: string; version_no: number; status: string }[];
}) {
  const [state, setState] = useState<QuoteFormState>(() => initialState(version));
  const [compareWith, setCompareWith] = useState('');
  const built = useMemo(() => buildPricingInput(version, state), [version, state]);
  const run = useMutation({
    mutationFn: () =>
      simulateVersion(productId, version.id, { ...built.input!, compare_with_version_id: compareWith || undefined }),
  });
  if (version.coverages.length === 0) {
    return <Typography color="text.secondary">Add coverages and premium rules first.</Typography>;
  }
  return (
    <Grid container spacing={3}>
      <Grid size={{ xs: 12, md: 5 }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 600, mb: 2 }}>
          Test inputs
        </Typography>
        <Stack spacing={2.5}>
          {version.rating_factors.map((f) =>
            isDerived(f) ? (
              <DobField
                key={f.key}
                factor={f}
                value={state.dob}
                error={built.errors.dob}
                prefilled={false}
                onChange={(dob) => setState((s) => ({ ...s, dob }))}
              />
            ) : (
              <FactorField
                key={f.key}
                factor={f}
                value={state.values[f.key] ?? ''}
                error={built.errors[f.key]}
                onChange={(val) => setState((s) => ({ ...s, values: { ...s.values, [f.key]: val } }))}
              />
            ),
          )}
          {version.coverages.map((c) => (
            <CoverageSelector
              key={c.code}
              coverage={c}
              currency={version.currency}
              choice={state.coverages[c.code]}
              accent="#0b4f8a"
              onChange={(patch) =>
                setState((s) => ({
                  ...s,
                  coverages: { ...s.coverages, [c.code]: { ...s.coverages[c.code], ...patch } },
                }))
              }
            />
          ))}
          {others.length > 0 && (
            <TextField select label="Compare with" value={compareWith} onChange={(e) => setCompareWith(e.target.value)}>
              <MenuItem value="">No comparison</MenuItem>
              {others.map((o) => (
                <MenuItem key={o.id} value={o.id}>
                  Version {o.version_no} ({o.status.toLowerCase()})
                </MenuItem>
              ))}
            </TextField>
          )}
          <Button
            variant="contained"
            startIcon={run.isPending ? <CircularProgress size={16} color="inherit" /> : <PlayArrowIcon />}
            disabled={!built.input || run.isPending}
            onClick={() => run.mutate()}
          >
            Run simulation
          </Button>
        </Stack>
      </Grid>
      <Grid size={{ xs: 12, md: 7 }}>
        {run.isError && <Alert severity="error">{describeError(run.error)}</Alert>}
        {run.data ? (
          <Grid container spacing={2}>
            <Grid size={{ xs: 12, lg: run.data.comparison ? 6 : 12 }}>
              <SimResult run={run.data.result} />
            </Grid>
            {run.data.comparison && (
              <Grid size={{ xs: 12, lg: 6 }}>
                <SimResult run={run.data.comparison} baseline={run.data.result} />
              </Grid>
            )}
          </Grid>
        ) : (
          <Box
            sx={{
              border: 1,
              borderStyle: 'dashed',
              borderColor: 'divider',
              borderRadius: 2,
              p: 4,
              textAlign: 'center',
              color: 'text.secondary',
            }}
          >
            Fill in test answers and run the simulation to see the full price breakdown. Nothing is saved.
          </Box>
        )}
      </Grid>
    </Grid>
  );
}

function SimResult({ run, baseline }: { run: SimulationRun; baseline?: SimulationRun }) {
  const diff = baseline?.premium && run.premium ? run.premium.total - baseline.premium.total : null;
  return (
    <Card variant="outlined">
      <CardContent>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 2 }}>
          <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>
            Version {run.version_no}
          </Typography>
          <StatusChip status={run.eligibility.eligible ? 'ELIGIBLE' : 'NOT_ELIGIBLE'} />
          {diff !== null && diff !== 0 && (
            <Chip
              size="small"
              color={diff > 0 ? 'warning' : 'success'}
              label={`${diff > 0 ? '+' : ''}${diff.toFixed(2)} vs v${baseline!.version_no}`}
            />
          )}
        </Stack>
        {!run.eligibility.eligible && (
          <Alert severity="error" sx={{ mb: 2 }}>
            {run.eligibility.failures.map((f) => (
              <div key={f.rule_id}>
                {f.code}: {f.message}
              </div>
            ))}
          </Alert>
        )}
        {run.premium && <PremiumBreakdownCard breakdown={run.premium} />}
      </CardContent>
    </Card>
  );
}

// ---- AD-06h Versions ----------------------------------------------------------------------------
function VersionsTab({ productId, currentId }: { productId: string; currentId: string }) {
  const versions = useQuery({ queryKey: ['versions', productId], queryFn: () => listVersions(productId) });
  if (versions.isPending) return <Skeleton height={160} />;
  if (versions.isError) return <ErrorAlert error={versions.error} onRetry={() => versions.refetch()} />;
  return (
    <Table size="small">
      <TableHead>
        <TableRow>
          <TableCell>Version</TableCell>
          <TableCell>Status</TableCell>
          <TableCell>Effective from</TableCell>
          <TableCell>Published</TableCell>
          <TableCell>Retired</TableCell>
          <TableCell />
        </TableRow>
      </TableHead>
      <TableBody>
        {versions.data.map((x) => (
          <TableRow key={x.id} selected={x.id === currentId}>
            <TableCell>v{x.version_no}</TableCell>
            <TableCell>
              <StatusChip status={x.status} />
            </TableCell>
            <TableCell>{formatDate(x.effective_from)}</TableCell>
            <TableCell>{formatDateTime(x.published_at)}</TableCell>
            <TableCell>{formatDateTime(x.retired_at)}</TableCell>
            <TableCell align="right">
              {x.id !== currentId && (
                <Button size="small" component={RouterLink} to={`/admin/products/${productId}/versions/${x.id}`}>
                  Open
                </Button>
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

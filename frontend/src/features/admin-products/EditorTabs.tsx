// AD-06a…AD-06f editor tabs (SDD §8.8). Each tab edits a local copy and saves it with one PATCH/PUT.
import { FormControlLabel, Grid, MenuItem, Switch, TextField } from '@mui/material';
import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';
import {
  putCoverages,
  putEligibilityRules,
  putPremiumRules,
  putRequiredDocuments,
  updateVersion,
  type CoverageInput,
} from '../../services/products';
import type {
  EligibilityRule,
  FactorType,
  Operator,
  PremiumRule,
  RatingFactor,
  RequiredDocument,
  RuleType,
  VersionAdmin,
} from '../../types/products';
import { humanize } from '../../utils/format';
import { RowList, SaveBar } from './editorParts';
import { OPERATOR_LABEL, badRows, badRowsFrom, parseValue, showValue, valueHint } from './editorUtils';

export interface TabProps {
  productId: string;
  version: VersionAdmin;
  readOnly: boolean;
  onSaved: (v: VersionAdmin, message: string) => void;
}

function useSave(props: TabProps, message: string, fn: () => Promise<VersionAdmin>) {
  return useMutation({ mutationFn: fn, onSuccess: (v) => props.onSaved(v, message) });
}

const numOrNull = (s: string) => (s.trim() === '' ? null : Number(s));
const str = (n: number | null | undefined) => (n === null || n === undefined ? '' : String(n));

// ---- AD-06a General ---------------------------------------------------------------------------
export function GeneralTab(props: TabProps) {
  const v = props.version;
  const initial = {
    currency: v.currency,
    term_months: str(v.term_months),
    renewal_window_days: str(v.renewal_window_days),
    quote_validity_days: str(v.quote_validity_days),
    effective_from: v.effective_from ?? '',
    description: v.description ?? '',
    terms_text: v.terms_text ?? '',
  };
  const [form, setForm] = useState(initial);
  const dirty = JSON.stringify(form) !== JSON.stringify(initial);
  const save = useSave(props, 'General settings saved', () =>
    updateVersion(props.productId, v.id, {
      version: v.version,
      currency: form.currency.toUpperCase(),
      term_months: numOrNull(form.term_months),
      renewal_window_days: numOrNull(form.renewal_window_days),
      quote_validity_days: Number(form.quote_validity_days),
      effective_from: form.effective_from || null,
      description: form.description || null,
      terms_text: form.terms_text || null,
    }),
  );
  const field = (key: keyof typeof initial, label: string, extra: object = {}) => (
    <TextField
      label={label}
      value={form[key]}
      onChange={(e) => setForm({ ...form, [key]: e.target.value })}
      disabled={props.readOnly}
      {...extra}
    />
  );
  return (
    <>
      <Grid container spacing={2}>
        <Grid size={{ xs: 6, md: 3 }}>{field('currency', 'Currency')}</Grid>
        <Grid size={{ xs: 6, md: 3 }}>{field('term_months', 'Term (months)', { type: 'number', required: true })}</Grid>
        <Grid size={{ xs: 6, md: 3 }}>{field('renewal_window_days', 'Renewal window (days)', { type: 'number' })}</Grid>
        <Grid size={{ xs: 6, md: 3 }}>{field('quote_validity_days', 'Quote validity (days)', { type: 'number' })}</Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          {field('effective_from', 'Effective from', {
            type: 'date',
            slotProps: { inputLabel: { shrink: true } },
            helperText: 'Defaults to the publish date',
          })}
        </Grid>
        <Grid size={12}>{field('description', 'Description', { multiline: true, minRows: 2 })}</Grid>
        <Grid size={12}>{field('terms_text', 'Policy terms', { multiline: true, minRows: 5 })}</Grid>
      </Grid>
      <SaveBar
        dirty={dirty}
        saving={save.isPending}
        readOnly={props.readOnly}
        onSave={() => save.mutate()}
        onReset={() => setForm(initial)}
        error={save.error}
      />
    </>
  );
}

// ---- AD-06c Rating factors --------------------------------------------------------------------
interface FactorRow {
  key: string;
  label: string;
  type: FactorType;
  required: boolean;
  min: string;
  max: string;
  allowed: string;
  derived: boolean;
}

const toFactorRow = (f: RatingFactor): FactorRow => ({
  key: f.key,
  label: f.label,
  type: f.type,
  required: Boolean(f.required),
  min: str(f.min),
  max: str(f.max),
  allowed: (f.allowed_values ?? []).join(', '),
  derived: f.derived_from === 'applicant.date_of_birth',
});

function fromFactorRow(r: FactorRow): RatingFactor {
  const numeric = r.type === 'INTEGER' || r.type === 'DECIMAL';
  const out: RatingFactor = { key: r.key.trim(), label: r.label.trim(), type: r.type, required: r.required };
  if (numeric && r.min.trim() !== '') out.min = Number(r.min);
  if (numeric && r.max.trim() !== '') out.max = Number(r.max);
  if (r.type === 'ENUM')
    out.allowed_values = r.allowed
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
  if (r.type === 'INTEGER' && r.derived) out.derived_from = 'applicant.date_of_birth';
  return out;
}

export function FactorsTab(props: TabProps) {
  const initial = props.version.rating_factors.map(toFactorRow);
  const [rows, setRows] = useState(initial);
  const dirty = JSON.stringify(rows) !== JSON.stringify(initial);
  const save = useSave(props, 'Rating factors saved', () =>
    updateVersion(props.productId, props.version.id, {
      version: props.version.version,
      rating_factors: rows.map(fromFactorRow),
    }),
  );
  // Factor errors are reported as rating_factors[i]; map them to rows.
  const highlight = new Set<number>();
  for (const d of save.error ? badRowsFrom(save.error) : []) highlight.add(d);
  return (
    <>
      <RowList
        rows={rows}
        readOnly={props.readOnly}
        highlight={highlight}
        onChange={setRows}
        addLabel="Add rating factor"
        empty="No rating factors. Add the questions your rules need (for example age or tobacco use)."
        newRow={(): FactorRow => ({
          key: '',
          label: '',
          type: 'BOOLEAN',
          required: true,
          min: '',
          max: '',
          allowed: '',
          derived: false,
        })}
        render={(r, update) => (
          <Grid container spacing={1.5}>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                size="small"
                label="Key"
                value={r.key}
                onChange={(e) => update({ key: e.target.value })}
                disabled={props.readOnly}
                helperText="lower_case, used by rules"
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 5 }}>
              <TextField
                size="small"
                label="Question label"
                value={r.label}
                onChange={(e) => update({ label: e.target.value })}
                disabled={props.readOnly}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField
                size="small"
                select
                label="Type"
                value={r.type}
                onChange={(e) => update({ type: e.target.value as FactorType })}
                disabled={props.readOnly}
              >
                {(['INTEGER', 'DECIMAL', 'BOOLEAN', 'ENUM', 'DATE', 'TEXT'] as const).map((t) => (
                  <MenuItem key={t} value={t}>
                    {humanize(t)}
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
            {(r.type === 'INTEGER' || r.type === 'DECIMAL') && (
              <>
                <Grid size={{ xs: 6, sm: 2 }}>
                  <TextField
                    size="small"
                    type="number"
                    label="Min"
                    value={r.min}
                    onChange={(e) => update({ min: e.target.value })}
                    disabled={props.readOnly}
                  />
                </Grid>
                <Grid size={{ xs: 6, sm: 2 }}>
                  <TextField
                    size="small"
                    type="number"
                    label="Max"
                    value={r.max}
                    onChange={(e) => update({ max: e.target.value })}
                    disabled={props.readOnly}
                  />
                </Grid>
              </>
            )}
            {r.type === 'ENUM' && (
              <Grid size={{ xs: 12, sm: 6 }}>
                <TextField
                  size="small"
                  label="Allowed values"
                  value={r.allowed}
                  onChange={(e) => update({ allowed: e.target.value })}
                  disabled={props.readOnly}
                  helperText="Comma-separated, e.g. TIER_1, TIER_2"
                />
              </Grid>
            )}
            <Grid size={{ xs: 12, sm: 'auto' }}>
              <FormControlLabel
                control={
                  <Switch
                    checked={r.required}
                    onChange={(e) => update({ required: e.target.checked })}
                    disabled={props.readOnly}
                  />
                }
                label="Required"
              />
              {r.type === 'INTEGER' && (
                <FormControlLabel
                  control={
                    <Switch
                      checked={r.derived}
                      onChange={(e) => update({ derived: e.target.checked })}
                      disabled={props.readOnly}
                    />
                  }
                  label="Age from date of birth"
                />
              )}
            </Grid>
          </Grid>
        )}
      />
      <SaveBar
        dirty={dirty}
        saving={save.isPending}
        readOnly={props.readOnly}
        onSave={() => save.mutate()}
        onReset={() => setRows(initial)}
        error={save.error}
      />
    </>
  );
}

// ---- AD-06b Coverages ---------------------------------------------------------------------------
interface CoverageRow {
  code: string;
  name: string;
  description: string;
  is_mandatory: boolean;
  min: string;
  max: string;
  step: string;
  deductible: string;
  waiting: string;
  exclusions: string;
}

export function CoveragesTab(props: TabProps) {
  const initial: CoverageRow[] = props.version.coverages.map((c) => ({
    code: c.code,
    name: c.name,
    description: c.description,
    is_mandatory: c.is_mandatory,
    min: str(c.sum_insured_min),
    max: str(c.sum_insured_max),
    step: str(c.sum_insured_step),
    deductible: str(c.deductible_amount),
    waiting: str(c.waiting_period_days),
    exclusions: c.exclusions_text ?? '',
  }));
  const [rows, setRows] = useState(initial);
  const dirty = JSON.stringify(rows) !== JSON.stringify(initial);
  const save = useSave(props, 'Coverages saved', () => {
    const items: CoverageInput[] = rows.map((r, i) => ({
      code: r.code.trim().toUpperCase(),
      name: r.name.trim(),
      description: r.description.trim(),
      is_mandatory: r.is_mandatory,
      sum_insured_min: Number(r.min),
      sum_insured_max: Number(r.max),
      sum_insured_step: Number(r.step),
      deductible_amount: numOrNull(r.deductible),
      waiting_period_days: numOrNull(r.waiting),
      exclusions_text: r.exclusions.trim() || null,
      display_order: i + 1,
    }));
    return putCoverages(props.productId, props.version.id, props.version.version, items);
  });
  const ro = props.readOnly;
  return (
    <>
      <RowList
        rows={rows}
        readOnly={ro}
        movable
        highlight={badRows(save.error)}
        onChange={setRows}
        addLabel="Add coverage"
        empty="No coverages yet. A product needs at least one mandatory coverage."
        newRow={() => ({
          code: '',
          name: '',
          description: '',
          is_mandatory: rows.length === 0,
          min: '100000',
          max: '1000000',
          step: '50000',
          deductible: '',
          waiting: '',
          exclusions: '',
        })}
        render={(r, update) => (
          <Grid container spacing={1.5}>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField
                size="small"
                label="Code"
                value={r.code}
                onChange={(e) => update({ code: e.target.value.toUpperCase() })}
                disabled={ro}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField
                size="small"
                label="Name"
                value={r.name}
                onChange={(e) => update({ name: e.target.value })}
                disabled={ro}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 3 }}>
              <FormControlLabel
                control={
                  <Switch
                    checked={r.is_mandatory}
                    onChange={(e) => update({ is_mandatory: e.target.checked })}
                    disabled={ro}
                  />
                }
                label="Mandatory"
              />
            </Grid>
            <Grid size={12}>
              <TextField
                size="small"
                label="Description"
                value={r.description}
                onChange={(e) => update({ description: e.target.value })}
                disabled={ro}
              />
            </Grid>
            {(
              [
                ['min', 'Sum insured min'],
                ['max', 'Sum insured max'],
                ['step', 'Step'],
                ['deductible', 'Deductible'],
                ['waiting', 'Waiting days'],
              ] as const
            ).map(([k, label]) => (
              <Grid key={k} size={{ xs: 6, sm: 'grow' }}>
                <TextField
                  size="small"
                  type="number"
                  label={label}
                  value={r[k]}
                  onChange={(e) => update({ [k]: e.target.value } as Partial<CoverageRow>)}
                  disabled={ro}
                />
              </Grid>
            ))}
            <Grid size={12}>
              <TextField
                size="small"
                label="Exclusions"
                value={r.exclusions}
                onChange={(e) => update({ exclusions: e.target.value })}
                disabled={ro}
                multiline
              />
            </Grid>
          </Grid>
        )}
      />
      <SaveBar
        dirty={dirty}
        saving={save.isPending}
        readOnly={ro}
        onSave={() => save.mutate()}
        onReset={() => setRows(initial)}
        error={save.error}
      />
    </>
  );
}

// ---- AD-06d Premium rules -----------------------------------------------------------------------
interface RuleRow {
  rule_type: RuleType;
  coverage_code: string;
  factor_key: string;
  operator: string;
  value: string;
  method: string;
  amount: string;
  description: string;
}

const RULE_HELP: Record<RuleType, string> = {
  BASE_RATE: 'Premium = sum insured × rate (0.015 = 1.5%)',
  FIXED_BASE: 'Fixed base premium for the coverage',
  ADJUSTMENT: 'Changes the premium when a condition is true',
  MINIMUM_PREMIUM: 'The premium is never lower than this',
  TAX_PERCENT: 'Tax on the subtotal as a fraction (0.18 = 18%)',
};

export function PremiumRulesTab(props: TabProps) {
  const initial: RuleRow[] = props.version.premium_rules.map((r) => ({
    rule_type: r.rule_type,
    coverage_code: r.coverage_code ?? '',
    factor_key: r.factor_key ?? '',
    operator: r.operator ?? '',
    value: showValue(r.comparison_value),
    method: r.adjustment_method ?? '',
    amount: String(Number(r.amount)),
    description: r.description,
  }));
  const [rows, setRows] = useState(initial);
  const dirty = JSON.stringify(rows) !== JSON.stringify(initial);
  const factors = props.version.rating_factors;
  const coverages = props.version.coverages;
  const save = useSave(props, 'Premium rules saved', () => {
    const items: PremiumRule[] = rows.map((r, i) => {
      const adj = r.rule_type === 'ADJUSTMENT';
      const perCoverage = adj || r.rule_type === 'BASE_RATE' || r.rule_type === 'FIXED_BASE';
      return {
        rule_type: r.rule_type,
        priority: (i + 1) * 10,
        coverage_code: perCoverage && r.coverage_code ? r.coverage_code : null,
        factor_key: adj ? r.factor_key || null : null,
        operator: adj ? ((r.operator || null) as Operator | null) : null,
        comparison_value: adj ? parseValue(r.value) : null,
        adjustment_method: adj ? ((r.method || null) as 'MULTIPLY' | 'ADD' | null) : null,
        amount: r.amount.trim() || '0',
        description: r.description.trim(),
      };
    });
    return putPremiumRules(props.productId, props.version.id, props.version.version, items);
  });
  const ro = props.readOnly;
  return (
    <>
      <RowList
        rows={rows}
        readOnly={ro}
        movable
        highlight={badRows(save.error)}
        onChange={setRows}
        addLabel="Add premium rule"
        empty="No premium rules. Each coverage needs a base rate or fixed base rule."
        newRow={(): RuleRow => ({
          rule_type: 'ADJUSTMENT',
          coverage_code: coverages[0]?.code ?? '',
          factor_key: factors[0]?.key ?? '',
          operator: 'EQ',
          value: 'true',
          method: 'MULTIPLY',
          amount: '1.1',
          description: '',
        })}
        render={(r, update) => (
          <Grid container spacing={1.5}>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                size="small"
                select
                label="Rule type"
                value={r.rule_type}
                onChange={(e) => update({ rule_type: e.target.value as RuleType })}
                disabled={ro}
                helperText={RULE_HELP[r.rule_type]}
              >
                {(Object.keys(RULE_HELP) as RuleType[]).map((t) => (
                  <MenuItem key={t} value={t}>
                    {humanize(t)}
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
            {(r.rule_type === 'BASE_RATE' || r.rule_type === 'FIXED_BASE' || r.rule_type === 'ADJUSTMENT') && (
              <Grid size={{ xs: 12, sm: 4 }}>
                <TextField
                  size="small"
                  select
                  label="Coverage"
                  value={r.coverage_code}
                  onChange={(e) => update({ coverage_code: e.target.value })}
                  disabled={ro}
                  helperText={r.rule_type === 'ADJUSTMENT' ? 'Empty = whole product' : ' '}
                >
                  {r.rule_type === 'ADJUSTMENT' && <MenuItem value="">Whole product</MenuItem>}
                  {coverages.map((c) => (
                    <MenuItem key={c.code} value={c.code}>
                      {c.name}
                    </MenuItem>
                  ))}
                </TextField>
              </Grid>
            )}
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                size="small"
                label={
                  r.rule_type === 'BASE_RATE' || r.rule_type === 'TAX_PERCENT'
                    ? 'Rate'
                    : r.method === 'MULTIPLY' && r.rule_type === 'ADJUSTMENT'
                      ? 'Multiply by'
                      : 'Amount'
                }
                value={r.amount}
                onChange={(e) => update({ amount: e.target.value })}
                disabled={ro}
                slotProps={{ htmlInput: { inputMode: 'decimal' } }}
              />
            </Grid>
            {r.rule_type === 'ADJUSTMENT' && (
              <>
                <Grid size={{ xs: 12, sm: 3 }}>
                  <TextField
                    size="small"
                    select
                    label="When"
                    value={r.factor_key}
                    onChange={(e) => update({ factor_key: e.target.value })}
                    disabled={ro}
                  >
                    {factors.map((f) => (
                      <MenuItem key={f.key} value={f.key}>
                        {f.label}
                      </MenuItem>
                    ))}
                  </TextField>
                </Grid>
                <Grid size={{ xs: 12, sm: 3 }}>
                  <TextField
                    size="small"
                    select
                    label="Is"
                    value={r.operator}
                    onChange={(e) => update({ operator: e.target.value })}
                    disabled={ro}
                  >
                    {Object.entries(OPERATOR_LABEL)
                      .filter(([k]) => k !== 'EXISTS')
                      .map(([k, label]) => (
                        <MenuItem key={k} value={k}>
                          {label}
                        </MenuItem>
                      ))}
                  </TextField>
                </Grid>
                <Grid size={{ xs: 12, sm: 3 }}>
                  <TextField
                    size="small"
                    label="Value"
                    value={r.value}
                    onChange={(e) => update({ value: e.target.value })}
                    disabled={ro}
                    helperText={valueHint(r.operator)}
                  />
                </Grid>
                <Grid size={{ xs: 12, sm: 3 }}>
                  <TextField
                    size="small"
                    select
                    label="Then"
                    value={r.method}
                    onChange={(e) => update({ method: e.target.value })}
                    disabled={ro}
                  >
                    <MenuItem value="MULTIPLY">Multiply</MenuItem>
                    <MenuItem value="ADD">Add amount</MenuItem>
                  </TextField>
                </Grid>
              </>
            )}
            <Grid size={12}>
              <TextField
                size="small"
                label="Description (shown in the price breakdown)"
                value={r.description}
                onChange={(e) => update({ description: e.target.value })}
                disabled={ro}
              />
            </Grid>
          </Grid>
        )}
      />
      <SaveBar
        dirty={dirty}
        saving={save.isPending}
        readOnly={ro}
        onSave={() => save.mutate()}
        onReset={() => setRows(initial)}
        error={save.error}
      />
    </>
  );
}

// ---- AD-06e Eligibility rules -------------------------------------------------------------------
export function EligibilityTab(props: TabProps) {
  const initial = props.version.eligibility_rules.map((r) => ({
    factor_key: r.factor_key,
    operator: r.operator as string,
    value: showValue(r.comparison_value),
    failure_code: r.failure_code,
    failure_message: r.failure_message,
  }));
  const [rows, setRows] = useState(initial);
  const dirty = JSON.stringify(rows) !== JSON.stringify(initial);
  const save = useSave(props, 'Eligibility rules saved', () => {
    const items: EligibilityRule[] = rows.map((r, i) => ({
      factor_key: r.factor_key,
      operator: r.operator as Operator,
      comparison_value: parseValue(r.value),
      failure_code: r.failure_code.trim().toUpperCase(),
      failure_message: r.failure_message.trim(),
      priority: (i + 1) * 10,
    }));
    return putEligibilityRules(props.productId, props.version.id, props.version.version, items);
  });
  const ro = props.readOnly;
  const factors = props.version.rating_factors;
  return (
    <>
      <RowList
        rows={rows}
        readOnly={ro}
        movable
        highlight={badRows(save.error)}
        onChange={setRows}
        addLabel="Add eligibility rule"
        empty="No eligibility rules — everyone is eligible."
        newRow={() => ({
          factor_key: factors[0]?.key ?? '',
          operator: 'BETWEEN',
          value: '[18, 65]',
          failure_code: '',
          failure_message: '',
        })}
        render={(r, update) => (
          <Grid container spacing={1.5}>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                size="small"
                select
                label="Answer to"
                value={r.factor_key}
                onChange={(e) => update({ factor_key: e.target.value })}
                disabled={ro}
              >
                {factors.map((f) => (
                  <MenuItem key={f.key} value={f.key}>
                    {f.label}
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                size="small"
                select
                label="Must be"
                value={r.operator}
                onChange={(e) => update({ operator: e.target.value })}
                disabled={ro}
              >
                {Object.entries(OPERATOR_LABEL).map(([k, label]) => (
                  <MenuItem key={k} value={k}>
                    {label}
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                size="small"
                label="Value"
                value={r.value}
                onChange={(e) => update({ value: e.target.value })}
                disabled={ro}
                helperText={valueHint(r.operator)}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                size="small"
                label="Failure code"
                value={r.failure_code}
                onChange={(e) => update({ failure_code: e.target.value.toUpperCase() })}
                disabled={ro}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 8 }}>
              <TextField
                size="small"
                label="Message shown to the applicant"
                value={r.failure_message}
                onChange={(e) => update({ failure_message: e.target.value })}
                disabled={ro}
              />
            </Grid>
          </Grid>
        )}
      />
      <SaveBar
        dirty={dirty}
        saving={save.isPending}
        readOnly={ro}
        onSave={() => save.mutate()}
        onReset={() => setRows(initial)}
        error={save.error}
      />
    </>
  );
}

// ---- AD-06f Required documents ------------------------------------------------------------------
const DOC_TYPES = [
  'IDENTITY_PROOF',
  'ADDRESS_PROOF',
  'AGE_PROOF',
  'INCOME_PROOF',
  'MEDICAL_REPORT',
  'VEHICLE_REGISTRATION',
  'PROPERTY_PROOF',
  'PHOTOGRAPH',
  'OTHER',
];

export function DocumentsTab(props: TabProps) {
  const initial = props.version.required_documents.map((d) => ({ ...d, max_files: String(d.max_files) }));
  const [rows, setRows] = useState(initial);
  const dirty = JSON.stringify(rows) !== JSON.stringify(initial);
  const save = useSave(props, 'Required documents saved', () => {
    const items: RequiredDocument[] = rows.map((r) => ({
      ...r,
      description: r.description.trim(),
      max_files: Number(r.max_files),
    }));
    return putRequiredDocuments(props.productId, props.version.id, props.version.version, items);
  });
  const ro = props.readOnly;
  return (
    <>
      <RowList
        rows={rows}
        readOnly={ro}
        highlight={badRows(save.error)}
        onChange={setRows}
        addLabel="Add document"
        empty="No documents required."
        newRow={() => ({
          document_type: DOC_TYPES.find((t) => !rows.some((r) => r.document_type === t)) ?? 'OTHER',
          is_mandatory: true,
          description: '',
          max_files: '1',
        })}
        render={(r, update) => (
          <Grid container spacing={1.5} sx={{ alignItems: 'center' }}>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                size="small"
                select
                label="Document"
                value={r.document_type}
                onChange={(e) => update({ document_type: e.target.value })}
                disabled={ro}
              >
                {DOC_TYPES.map((t) => (
                  <MenuItem key={t} value={t}>
                    {humanize(t)}
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 5 }}>
              <TextField
                size="small"
                label="Description"
                value={r.description}
                onChange={(e) => update({ description: e.target.value })}
                disabled={ro}
              />
            </Grid>
            <Grid size={{ xs: 6, sm: 1.5 }}>
              <TextField
                size="small"
                type="number"
                label="Max files"
                value={r.max_files}
                onChange={(e) => update({ max_files: e.target.value })}
                disabled={ro}
                slotProps={{ htmlInput: { min: 1, max: 10 } }}
              />
            </Grid>
            <Grid size={{ xs: 6, sm: 1.5 }}>
              <FormControlLabel
                control={
                  <Switch
                    checked={r.is_mandatory}
                    onChange={(e) => update({ is_mandatory: e.target.checked })}
                    disabled={ro}
                  />
                }
                label="Required"
              />
            </Grid>
          </Grid>
        )}
      />
      <SaveBar
        dirty={dirty}
        saving={save.isPending}
        readOnly={ro}
        onSave={() => save.mutate()}
        onReset={() => setRows(initial)}
        error={save.error}
      />
    </>
  );
}

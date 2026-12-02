// Inputs generated from rating factors and coverage choosers (SDD §8.8 C-05), shared with AD-06g Simulate.
import AddIcon from '@mui/icons-material/Add';
import LockIcon from '@mui/icons-material/Lock';
import RemoveIcon from '@mui/icons-material/Remove';
import {
  Box,
  Checkbox,
  Chip,
  Collapse,
  FormControlLabel,
  FormHelperText,
  IconButton,
  MenuItem,
  Slider,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from '@mui/material';
import type { Coverage, RatingFactor } from '../../types/products';
import { formatCompactMoney, formatMoney } from '../../utils/format';
import { ageFrom, type RawValue } from './quoteForm';

export function DobField(props: {
  factor: RatingFactor;
  value: string;
  error?: string;
  prefilled: boolean;
  onChange: (v: string) => void;
}) {
  const age = props.value ? ageFrom(props.value) : null;
  const helper =
    props.error ??
    (age !== null && age >= 0
      ? `Age ${age}${props.prefilled ? ' · from your profile' : ''}`
      : 'Used to work out your age');
  return (
    <TextField
      type="date"
      label="Date of birth"
      required={props.factor.required}
      value={props.value}
      onChange={(e) => props.onChange(e.target.value)}
      error={Boolean(props.error)}
      helperText={helper}
      slotProps={{ inputLabel: { shrink: true }, htmlInput: { max: new Date().toISOString().slice(0, 10) } }}
      sx={{ maxWidth: 320 }}
    />
  );
}

export function FactorField(props: {
  factor: RatingFactor;
  value: RawValue;
  error?: string;
  onChange: (v: RawValue) => void;
}) {
  const { factor: f, value, error, onChange } = props;
  const label = `${f.label}${f.required ? ' *' : ''}`;
  if (f.type === 'BOOLEAN') {
    return (
      <Box>
        <Typography component="div" id={`${f.key}-label`} sx={{ mb: 1, fontWeight: 500 }}>
          {label}
        </Typography>
        <ToggleButtonGroup
          exclusive
          value={value === '' ? null : value}
          onChange={(_, v: boolean | null) => v !== null && onChange(v)}
          aria-labelledby={`${f.key}-label`}
          color="primary"
        >
          <ToggleButton value={true} sx={{ px: 3 }}>
            Yes
          </ToggleButton>
          <ToggleButton value={false} sx={{ px: 3 }}>
            No
          </ToggleButton>
        </ToggleButtonGroup>
        {error && <FormHelperText error>{error}</FormHelperText>}
      </Box>
    );
  }
  if (f.type === 'ENUM') {
    const options = f.allowed_values ?? [];
    if (options.length <= 4) {
      return (
        <Box>
          <Typography component="div" id={`${f.key}-label`} sx={{ mb: 1, fontWeight: 500 }}>
            {label}
          </Typography>
          <ToggleButtonGroup
            exclusive
            value={value === '' ? null : value}
            onChange={(_, v: string | null) => v !== null && onChange(v)}
            aria-labelledby={`${f.key}-label`}
            color="primary"
            sx={{ flexWrap: 'wrap' }}
          >
            {options.map((o) => (
              <ToggleButton key={o} value={o}>
                {o.replaceAll('_', ' ')}
              </ToggleButton>
            ))}
          </ToggleButtonGroup>
          {error && <FormHelperText error>{error}</FormHelperText>}
        </Box>
      );
    }
    return (
      <TextField
        select
        label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        error={Boolean(error)}
        helperText={error}
        sx={{ maxWidth: 320 }}
      >
        {options.map((o) => (
          <MenuItem key={o} value={o}>
            {o.replaceAll('_', ' ')}
          </MenuItem>
        ))}
      </TextField>
    );
  }
  const numeric = f.type === 'INTEGER' || f.type === 'DECIMAL';
  const range = numeric && f.min !== undefined && f.max !== undefined ? `Between ${f.min} and ${f.max}` : undefined;
  return (
    <TextField
      label={label}
      type={numeric ? 'number' : f.type === 'DATE' ? 'date' : 'text'}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      error={Boolean(error)}
      helperText={error ?? range}
      slotProps={{
        inputLabel: f.type === 'DATE' ? { shrink: true } : undefined,
        htmlInput: numeric
          ? { min: f.min, max: f.max, step: f.type === 'INTEGER' ? 1 : 'any', inputMode: 'decimal' }
          : { maxLength: 500 },
      }}
      sx={{ maxWidth: 320 }}
    />
  );
}

export function CoverageSelector(props: {
  coverage: Coverage;
  currency: string;
  choice: { selected: boolean; amount: number };
  error?: string;
  accent: string;
  onChange: (patch: Partial<{ selected: boolean; amount: number }>) => void;
}) {
  const { coverage: c, currency, choice, error, accent, onChange } = props;
  const steps = Math.round((c.sum_insured_max - c.sum_insured_min) / c.sum_insured_step);
  const marks =
    steps <= 12
      ? undefined
      : [
          { value: c.sum_insured_min, label: formatCompactMoney(c.sum_insured_min, currency) },
          { value: c.sum_insured_max, label: formatCompactMoney(c.sum_insured_max, currency) },
        ];
  const move = (delta: number) =>
    onChange({
      amount: Math.min(c.sum_insured_max, Math.max(c.sum_insured_min, choice.amount + delta * c.sum_insured_step)),
    });
  return (
    <Box
      sx={{
        border: 1,
        borderColor: choice.selected ? accent : 'divider',
        borderRadius: 2,
        p: 2,
        bgcolor: choice.selected ? 'action.hover' : 'transparent',
        transition: 'border-color .2s, background-color .2s',
      }}
    >
      <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
        <FormControlLabel
          control={
            <Checkbox
              checked={choice.selected}
              disabled={c.is_mandatory}
              onChange={(e) => onChange({ selected: e.target.checked })}
            />
          }
          label={
            <Box>
              <Typography sx={{ fontWeight: 600 }}>{c.name}</Typography>
              <Typography variant="body2" color="text.secondary">
                {c.description}
              </Typography>
            </Box>
          }
        />
        {c.is_mandatory && (
          <Tooltip title="This cover is always included">
            <Chip size="small" icon={<LockIcon />} label="Included" />
          </Tooltip>
        )}
      </Stack>
      <Collapse in={choice.selected}>
        <Box sx={{ px: { xs: 1, sm: 2 }, pt: 2 }}>
          <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center' }}>
            <Typography variant="body2" color="text.secondary" id={`${c.code}-si`}>
              Sum insured
            </Typography>
            <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
              <IconButton
                size="small"
                aria-label={`Decrease ${c.name} sum insured`}
                onClick={() => move(-1)}
                disabled={choice.amount <= c.sum_insured_min}
              >
                <RemoveIcon fontSize="small" />
              </IconButton>
              <Typography
                variant="h6"
                component="p"
                sx={{ minWidth: 120, textAlign: 'center', fontVariantNumeric: 'tabular-nums' }}
              >
                {formatMoney(choice.amount, currency, 0)}
              </Typography>
              <IconButton
                size="small"
                aria-label={`Increase ${c.name} sum insured`}
                onClick={() => move(1)}
                disabled={choice.amount >= c.sum_insured_max}
              >
                <AddIcon fontSize="small" />
              </IconButton>
            </Stack>
          </Stack>
          <Slider
            value={choice.amount}
            min={c.sum_insured_min}
            max={c.sum_insured_max}
            step={c.sum_insured_step}
            marks={marks ?? true}
            onChange={(_, v) => onChange({ amount: v as number })}
            valueLabelDisplay="auto"
            valueLabelFormat={(v) => formatCompactMoney(v, currency)}
            getAriaValueText={(v) => formatMoney(v, currency, 0)}
            aria-labelledby={`${c.code}-si`}
            sx={{ color: accent }}
          />
          {(c.deductible_amount || c.waiting_period_days) && (
            <Typography variant="caption" color="text.secondary">
              {c.deductible_amount ? `Deductible ${formatMoney(c.deductible_amount, currency, 0)}. ` : ''}
              {c.waiting_period_days ? `Waiting period ${c.waiting_period_days} days.` : ''}
            </Typography>
          )}
          {error && <FormHelperText error>{error}</FormHelperText>}
        </Box>
      </Collapse>
    </Box>
  );
}

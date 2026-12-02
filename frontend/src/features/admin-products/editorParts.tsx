// Building blocks for the product editor (AD-06): issue lists, row lists, value parsing.
import AddIcon from '@mui/icons-material/Add';
import ArrowDownwardIcon from '@mui/icons-material/ArrowDownward';
import ArrowUpwardIcon from '@mui/icons-material/ArrowUpward';
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutlined';
import {
  Alert,
  AlertTitle,
  Box,
  Button,
  CircularProgress,
  IconButton,
  Paper,
  Stack,
  Tooltip,
  Typography,
} from '@mui/material';
import type { ReactNode } from 'react';
import { describeError, toApiError } from '../../services/errors';
import { describeField } from './editorUtils';

export function SaveError({ error }: { error: unknown }) {
  if (!error) return null;
  const e = toApiError(error);
  if (e.code === 'VERSION_CONFLICT') {
    return <Alert severity="warning">Someone else changed this version. Reload the page to get the latest copy.</Alert>;
  }
  if (e.status === 422 && e.details.length) {
    return (
      <Alert severity="error">
        <AlertTitle>{e.message}</AlertTitle>
        <Box component="ul" sx={{ m: 0, pl: 2 }}>
          {e.details.map((d, i) => (
            <li key={i}>
              {d.field && <strong>{describeField(d.field)}: </strong>}
              {d.issue}
            </li>
          ))}
        </Box>
      </Alert>
    );
  }
  return <Alert severity="error">{describeError(error)}</Alert>;
}

export function SaveBar(props: {
  dirty: boolean;
  saving: boolean;
  readOnly: boolean;
  onSave: () => void;
  onReset: () => void;
  error: unknown;
}) {
  if (props.readOnly) return null;
  return (
    <Stack spacing={2} sx={{ mt: 3 }}>
      <SaveError error={props.error} />
      <Stack direction="row" spacing={1} sx={{ justifyContent: 'flex-end', alignItems: 'center' }}>
        {props.dirty && (
          <Typography variant="body2" color="warning.main" sx={{ mr: 1 }}>
            Unsaved changes
          </Typography>
        )}
        <Button onClick={props.onReset} disabled={!props.dirty || props.saving}>
          Discard
        </Button>
        <Button
          variant="contained"
          onClick={props.onSave}
          disabled={!props.dirty || props.saving}
          startIcon={props.saving ? <CircularProgress size={16} color="inherit" /> : undefined}
        >
          Save changes
        </Button>
      </Stack>
    </Stack>
  );
}

interface RowListProps<T> {
  rows: T[];
  readOnly: boolean;
  highlight?: Set<number>;
  addLabel: string;
  empty: string;
  onChange: (rows: T[]) => void;
  newRow: () => T;
  render: (row: T, update: (patch: Partial<T>) => void, index: number) => ReactNode;
  movable?: boolean;
}

/** Editable list of rows with add / remove / reorder. */
export function RowList<T>({
  rows,
  readOnly,
  highlight,
  addLabel,
  empty,
  onChange,
  newRow,
  render,
  movable,
}: RowListProps<T>) {
  const update = (i: number, patch: Partial<T>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const move = (i: number, d: number) => {
    const next = [...rows];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    onChange(next);
  };
  return (
    <Stack spacing={2}>
      {rows.length === 0 && <Typography color="text.secondary">{empty}</Typography>}
      {rows.map((row, i) => (
        <Paper
          key={i}
          variant="outlined"
          sx={{
            p: 2,
            borderColor: highlight?.has(i) ? 'error.main' : 'divider',
            borderWidth: highlight?.has(i) ? 2 : 1,
          }}
        >
          <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
            <Typography variant="caption" color="text.secondary" sx={{ mt: 1, minWidth: 22 }}>
              {i + 1}
            </Typography>
            <Box sx={{ flex: 1, minWidth: 0 }}>{render(row, (patch) => update(i, patch), i)}</Box>
            {!readOnly && (
              <Stack>
                {movable && (
                  <>
                    <Tooltip title="Move up">
                      <span>
                        <IconButton
                          size="small"
                          aria-label={`Move row ${i + 1} up`}
                          disabled={i === 0}
                          onClick={() => move(i, -1)}
                        >
                          <ArrowUpwardIcon fontSize="small" />
                        </IconButton>
                      </span>
                    </Tooltip>
                    <Tooltip title="Move down">
                      <span>
                        <IconButton
                          size="small"
                          aria-label={`Move row ${i + 1} down`}
                          disabled={i === rows.length - 1}
                          onClick={() => move(i, 1)}
                        >
                          <ArrowDownwardIcon fontSize="small" />
                        </IconButton>
                      </span>
                    </Tooltip>
                  </>
                )}
                <Tooltip title="Remove">
                  <IconButton
                    size="small"
                    aria-label={`Remove row ${i + 1}`}
                    onClick={() => onChange(rows.filter((_, j) => j !== i))}
                  >
                    <DeleteOutlineIcon fontSize="small" />
                  </IconButton>
                </Tooltip>
              </Stack>
            )}
          </Stack>
        </Paper>
      ))}
      {!readOnly && (
        <Button startIcon={<AddIcon />} onClick={() => onChange([...rows, newRow()])} sx={{ alignSelf: 'flex-start' }}>
          {addLabel}
        </Button>
      )}
    </Stack>
  );
}

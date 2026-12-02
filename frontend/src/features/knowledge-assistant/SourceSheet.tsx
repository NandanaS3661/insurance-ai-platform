// The full text of a cited passage (fetched with the user's own permissions), shown as a sheet inside the chat
// panel rather than a second modal — nested modals leave the drawer hidden from screen readers after closing.
import CloseIcon from '@mui/icons-material/Close';
import { Alert, Box, Chip, IconButton, Paper, Skeleton, Slide, Stack, Typography } from '@mui/material';
import { useQuery } from '@tanstack/react-query';
import { describeError } from '../../services/errors';
import { getSource } from '../../services/knowledge';
import type { Citation } from '../../types/knowledge';
import { humanize } from '../../utils/format';

export function SourceSheet({ citation, onClose }: { citation: Citation | null; onClose: () => void }) {
  const source = useQuery({
    queryKey: ['knowledge', 'source', citation?.chunk_id],
    queryFn: () => getSource(citation!.chunk_id),
    enabled: citation !== null,
  });
  return (
    <Slide direction="up" in={citation !== null} mountOnEnter unmountOnExit>
      <Paper
        role="region"
        aria-label={citation ? `Source ${citation.number}` : 'Source'}
        elevation={8}
        sx={{
          position: 'absolute',
          left: 0,
          right: 0,
          bottom: 0,
          maxHeight: '65%',
          overflowY: 'auto',
          p: 2,
          zIndex: 2,
        }}
      >
        <Stack direction="row" sx={{ alignItems: 'flex-start', gap: 1 }}>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography sx={{ fontWeight: 700 }}>
              [{citation?.number}] {citation?.document_title}
            </Typography>
            <Stack direction="row" spacing={1} sx={{ my: 1, flexWrap: 'wrap', rowGap: 1 }}>
              {citation && <Chip size="small" label={humanize(citation.doc_type)} />}
              {citation?.section && <Chip size="small" variant="outlined" label={citation.section} />}
              {citation?.page && <Chip size="small" variant="outlined" label={`Page ${citation.page}`} />}
            </Stack>
          </Box>
          <IconButton onClick={onClose} aria-label="Close source" size="small">
            <CloseIcon />
          </IconButton>
        </Stack>
        {source.isPending && <Skeleton variant="rounded" height={100} />}
        {source.isError && <Alert severity="error">{describeError(source.error)}</Alert>}
        {source.data && (
          <Typography variant="body2" sx={{ whiteSpace: 'pre-line' }}>
            {source.data.content}
          </Typography>
        )}
      </Paper>
    </Slide>
  );
}

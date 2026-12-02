// The assistant conversation: suggested questions, answers with numbered sources, feedback, loading and errors.
import CloseIcon from '@mui/icons-material/Close';
import DescriptionIcon from '@mui/icons-material/Description';
import SendIcon from '@mui/icons-material/Send';
import SupportAgentIcon from '@mui/icons-material/SupportAgent';
import ThumbDownOffAltIcon from '@mui/icons-material/ThumbDownOffAlt';
import ThumbUpOffAltIcon from '@mui/icons-material/ThumbUpOffAlt';
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome';
import {
  Alert,
  Avatar,
  Box,
  Chip,
  CircularProgress,
  IconButton,
  InputBase,
  Paper,
  Stack,
  Tooltip,
  Typography,
} from '@mui/material';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { describeError, toApiError } from '../../services/errors';
import { askQuestion, getSuggestions, sendFeedback, type ChatTurn } from '../../services/knowledge';
import type { AskResponse, Citation } from '../../types/knowledge';
import { MessageContent } from './MessageContent';
import { SourceSheet } from './SourceSheet';

const MAX_CHARS = 1000;

interface Exchange {
  id: number;
  question: string;
  answer?: AskResponse;
  error?: unknown;
  feedback?: 'UP' | 'DOWN';
}

export function ChatPanel(props: { productId?: string | null; productName?: string | null; onClose: () => void }) {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [draft, setDraft] = useState('');
  const [source, setSource] = useState<Citation | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const nextId = useRef(1);
  const suggestions = useQuery({
    queryKey: ['knowledge', 'suggestions'],
    queryFn: getSuggestions,
    staleTime: Infinity,
  });

  const ask = useMutation({
    mutationFn: ({ question, history }: { id: number; question: string; history: ChatTurn[] }) =>
      askQuestion(question, history, props.productId),
    onSuccess: (answer, { id }) => setExchanges((xs) => xs.map((x) => (x.id === id ? { ...x, answer } : x))),
    onError: (error, { id }) => setExchanges((xs) => xs.map((x) => (x.id === id ? { ...x, error } : x))),
  });

  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    if (typeof el.scrollTo === 'function') el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    else el.scrollTop = el.scrollHeight;
  }, [exchanges]);

  const submit = (text: string) => {
    const question = text.trim();
    if (question.length < 3 || ask.isPending) return;
    const history: ChatTurn[] = exchanges
      .filter((x) => x.answer && x.answer.outcome === 'ANSWERED')
      .map((x) => ({ question: x.question, answer: x.answer!.answer_markdown }));
    const id = nextId.current++;
    setExchanges((xs) => [...xs, { id, question }]);
    setDraft('');
    ask.mutate({ id, question, history });
    input.current?.focus();
  };

  const rate = async (x: Exchange, rating: 'UP' | 'DOWN') => {
    if (!x.answer || x.feedback) return;
    setExchanges((xs) => xs.map((e) => (e.id === x.id ? { ...e, feedback: rating } : e)));
    await sendFeedback(x.answer.query_id, rating).catch(() => undefined);
  };

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: '100%', position: 'relative' }}>
      <Box
        sx={{
          background: 'linear-gradient(120deg, #0b4f8a 0%, #0f766e 100%)',
          color: 'common.white',
          px: 2,
          py: 1.5,
          display: 'flex',
          alignItems: 'center',
          gap: 1.5,
        }}
      >
        <Avatar sx={{ bgcolor: 'rgba(255,255,255,.2)' }}>
          <AutoAwesomeIcon />
        </Avatar>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography sx={{ fontWeight: 700 }} id="assistant-title">
            Insurance assistant
          </Typography>
          <Typography variant="caption" sx={{ opacity: 0.85 }} noWrap component="div">
            {props.productName ? `Asking about ${props.productName}` : 'Answers from our policy documents'}
          </Typography>
        </Box>
        <IconButton onClick={props.onClose} sx={{ color: 'inherit' }} aria-label="Close assistant">
          <CloseIcon />
        </IconButton>
      </Box>

      <Box ref={scroller} sx={{ flex: 1, overflowY: 'auto', p: 2, bgcolor: 'background.default' }} aria-live="polite">
        {exchanges.length === 0 && (
          <Box>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
              Ask about cover, exclusions, waiting periods, documents or how to claim. I answer from our documents and
              show where each answer comes from.
            </Typography>
            <Stack spacing={1} sx={{ alignItems: 'flex-start' }}>
              {(suggestions.data ?? []).map((s) => (
                <Chip key={s} label={s} onClick={() => submit(s)} clickable variant="outlined" color="primary" />
              ))}
            </Stack>
          </Box>
        )}
        <Stack spacing={2}>
          {exchanges.map((x) => (
            <Box key={x.id}>
              <Box sx={{ display: 'flex', justifyContent: 'flex-end', mb: 1 }}>
                <Paper
                  elevation={0}
                  sx={{
                    bgcolor: 'primary.main',
                    color: 'primary.contrastText',
                    px: 1.5,
                    py: 1,
                    borderRadius: 2,
                    maxWidth: '85%',
                  }}
                >
                  <Typography variant="body2">{x.question}</Typography>
                </Paper>
              </Box>
              {!x.answer && !x.error && (
                <Stack direction="row" spacing={1} sx={{ alignItems: 'center', color: 'text.secondary' }}>
                  <CircularProgress size={16} aria-label="Searching documents" />
                  <Typography variant="body2">Searching our documents…</Typography>
                </Stack>
              )}
              {x.error !== undefined && (
                <Alert severity={toApiError(x.error).status === 429 ? 'warning' : 'error'}>
                  {/* The daily limit has a clearer server message than the generic "too many requests". */}
                  {toApiError(x.error).code === 'DAILY_LIMIT_REACHED'
                    ? toApiError(x.error).message
                    : describeError(x.error)}
                </Alert>
              )}
              {x.answer && (
                <Answer
                  exchange={x}
                  onCite={(n) => setSource(x.answer!.citations.find((c) => c.number === n) ?? null)}
                  onRate={(r) => void rate(x, r)}
                />
              )}
            </Box>
          ))}
        </Stack>
      </Box>

      <Box sx={{ p: 1.5, borderTop: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
        <Paper
          component="form"
          variant="outlined"
          onSubmit={(e) => {
            e.preventDefault();
            submit(draft);
          }}
          sx={{ display: 'flex', alignItems: 'flex-end', px: 1.5, py: 0.5, borderRadius: 3 }}
        >
          <InputBase
            inputRef={input}
            value={draft}
            onChange={(e) => setDraft(e.target.value.slice(0, MAX_CHARS))}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                submit(draft);
              }
            }}
            placeholder="Ask a question…"
            multiline
            maxRows={4}
            sx={{ flex: 1, py: 0.75 }}
            inputProps={{ 'aria-label': 'Your question', maxLength: MAX_CHARS }}
          />
          <IconButton
            type="submit"
            color="primary"
            disabled={draft.trim().length < 3 || ask.isPending}
            aria-label="Send"
          >
            <SendIcon />
          </IconButton>
        </Paper>
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.75, textAlign: 'center' }}>
          AI-generated from our documents · not advice or a decision · {draft.length}/{MAX_CHARS}
        </Typography>
      </Box>
      <SourceSheet citation={source} onClose={() => setSource(null)} />
    </Box>
  );
}

function Answer({
  exchange,
  onCite,
  onRate,
}: {
  exchange: Exchange;
  onCite: (n: number) => void;
  onRate: (r: 'UP' | 'DOWN') => void;
}) {
  const a = exchange.answer!;
  const notFound = a.outcome === 'INSUFFICIENT_CONTEXT';
  const passagesOnly = a.outcome === 'EXTRACTIVE' || a.outcome === 'FALLBACK';
  return (
    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2, maxWidth: '95%', bgcolor: 'background.paper' }}>
      <MessageContent text={a.answer_markdown} onCite={onCite} />
      {passagesOnly && (
        <Stack spacing={1} sx={{ mt: 1 }}>
          {a.citations.map((c) => (
            <Paper key={c.chunk_id} variant="outlined" sx={{ p: 1, bgcolor: 'action.hover' }}>
              <Typography variant="caption" sx={{ fontWeight: 700 }}>
                [{c.number}] {c.document_title}
                {c.section ? ` · ${c.section}` : ''}
              </Typography>
              <Typography variant="body2">{c.excerpt}</Typography>
            </Paper>
          ))}
        </Stack>
      )}
      {a.needs_human && (
        <Alert severity="info" icon={<SupportAgentIcon />} sx={{ mt: 1 }}>
          Your agent can help with this — they can look at your specific case.
        </Alert>
      )}
      {!passagesOnly && a.citations.length > 0 && (
        <Stack direction="row" spacing={0.75} sx={{ mt: 1.5, flexWrap: 'wrap', rowGap: 0.75 }}>
          {a.citations.map((c) => (
            <Chip
              key={c.chunk_id}
              size="small"
              icon={<DescriptionIcon />}
              label={`${c.number}. ${c.document_title}${c.section ? ` · ${c.section}` : ''}`}
              onClick={() => onCite(c.number)}
              variant="outlined"
              sx={{ maxWidth: '100%' }}
            />
          ))}
        </Stack>
      )}
      {!notFound && (
        <Stack direction="row" spacing={0.5} sx={{ mt: 1, alignItems: 'center' }}>
          <Typography variant="caption" color="text.secondary" sx={{ mr: 0.5 }}>
            {exchange.feedback ? 'Thanks for your feedback' : 'Was this helpful?'}
          </Typography>
          <Tooltip title="Helpful">
            <span>
              <IconButton
                size="small"
                aria-label="Helpful"
                disabled={Boolean(exchange.feedback)}
                onClick={() => onRate('UP')}
                color={exchange.feedback === 'UP' ? 'success' : 'default'}
              >
                <ThumbUpOffAltIcon fontSize="small" />
              </IconButton>
            </span>
          </Tooltip>
          <Tooltip title="Not helpful">
            <span>
              <IconButton
                size="small"
                aria-label="Not helpful"
                disabled={Boolean(exchange.feedback)}
                onClick={() => onRate('DOWN')}
                color={exchange.feedback === 'DOWN' ? 'error' : 'default'}
              >
                <ThumbDownOffAltIcon fontSize="small" />
              </IconButton>
            </span>
          </Tooltip>
        </Stack>
      )}
    </Paper>
  );
}

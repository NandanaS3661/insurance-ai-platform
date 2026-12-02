// Safe renderer for the assistant's small Markdown subset: paragraphs, "- " bullets, **bold** and [n] citations.
// It builds React elements only (no HTML injection), so text from documents can never run as markup.
import { Box, Link, Typography } from '@mui/material';
import type { ReactNode } from 'react';

function inline(text: string, onCite: (n: number) => void, keyPrefix: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|\[\d+\])/g).filter(Boolean);
  return parts.map((part, i) => {
    const key = `${keyPrefix}-${i}`;
    const cite = /^\[(\d+)\]$/.exec(part);
    if (cite) {
      const n = Number(cite[1]);
      return (
        <Link
          key={key}
          component="button"
          type="button"
          onClick={() => onCite(n)}
          aria-label={`Show source ${n}`}
          sx={{ verticalAlign: 'super', fontSize: '0.7em', fontWeight: 700, mx: 0.25, textDecoration: 'none' }}
        >
          [{n}]
        </Link>
      );
    }
    if (part.startsWith('**') && part.endsWith('**')) return <strong key={key}>{part.slice(2, -2)}</strong>;
    return <span key={key}>{part}</span>;
  });
}

export function MessageContent({ text, onCite }: { text: string; onCite: (n: number) => void }) {
  const blocks: ReactNode[] = [];
  let bullets: string[] = [];
  const flush = (i: number) => {
    if (bullets.length) {
      blocks.push(
        <Box key={`ul-${i}`} component="ul" sx={{ m: 0, pl: 2.5, '& li': { mb: 0.5 } }}>
          {bullets.map((b, j) => (
            <li key={j}>{inline(b, onCite, `li-${i}-${j}`)}</li>
          ))}
        </Box>,
      );
      bullets = [];
    }
  };
  text.split('\n').forEach((line, i) => {
    const bullet = /^\s*[-*•]\s+(.*)$/.exec(line);
    if (bullet) {
      bullets.push(bullet[1]);
      return;
    }
    flush(i);
    if (line.trim()) {
      blocks.push(
        <Typography key={`p-${i}`} variant="body2" sx={{ mb: 1, '&:last-child': { mb: 0 } }}>
          {inline(line, onCite, `p-${i}`)}
        </Typography>,
      );
    }
  });
  flush(-1);
  return <Box sx={{ '& ul': { typography: 'body2' } }}>{blocks}</Box>;
}

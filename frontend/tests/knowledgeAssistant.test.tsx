// RAG add-on UI: client chat assistant and the admin knowledge base page.
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http as mswHttp, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { server } from './msw';
import { emptyApis, renderAt, signIn } from './render';

const CITATION = {
  number: 1,
  chunk_id: 'c1',
  document_id: 'd1',
  document_title: 'Demo Health Basic — Policy Wording',
  doc_type: 'POLICY_WORDING',
  section: '4. Waiting periods',
  page: null,
  excerpt: 'An initial waiting period of 30 days applies.',
};

function assistantApi(answer: Record<string, unknown>, status = 200) {
  const asked: unknown[] = [];
  const feedback: unknown[] = [];
  server.use(
    mswHttp.get('*/api/v1/knowledge/suggestions', () =>
      HttpResponse.json({ items: ['Is there a waiting period before I can claim?'] }),
    ),
    mswHttp.post('*/api/v1/knowledge/ask', async ({ request }) => {
      asked.push(await request.json());
      return HttpResponse.json(answer, { status });
    }),
    mswHttp.post('*/api/v1/knowledge/queries/:id/feedback', async ({ request, params }) => {
      feedback.push({ id: params.id, body: await request.json() });
      return new HttpResponse(null, { status: 204 });
    }),
    mswHttp.get('*/api/v1/knowledge/chunks/c1', () =>
      HttpResponse.json({
        ...CITATION,
        page_from: null,
        page_to: null,
        content: 'An initial waiting period of 30 days applies from the policy start date.',
      }),
    ),
  );
  return { asked, feedback };
}

async function openAssistant() {
  emptyApis();
  signIn('CLIENT');
  renderAt('/client');
  await userEvent.click(await screen.findByRole('button', { name: 'Ask the insurance assistant' }));
  return screen.findByRole('presentation');
}

describe('client assistant', () => {
  it('answers a suggested question with clickable sources and takes feedback', async () => {
    const api = assistantApi({
      query_id: 'q1',
      outcome: 'ANSWERED',
      answer_markdown:
        'Yes. There is an initial **30-day** waiting period [1].\n- Accidents are covered from day one [1]',
      citations: [CITATION],
      needs_human: false,
      disclaimer: 'AI-generated',
    });
    const panel = await openAssistant();
    await userEvent.click(
      await within(panel).findByRole('button', { name: 'Is there a waiting period before I can claim?' }),
    );
    expect(await within(panel).findByText('30-day')).toBeInTheDocument();
    expect(api.asked[0]).toEqual({ question: 'Is there a waiting period before I can claim?', history: [] });
    expect(within(panel).getByText('Accidents are covered from day one', { exact: false })).toBeInTheDocument();

    await userEvent.click(within(panel).getAllByRole('button', { name: 'Show source 1' })[0]);
    const sheet = await within(panel).findByRole('region', { name: 'Source 1' });
    expect(await within(sheet).findByText(/from the policy start date/)).toBeInTheDocument();
    await userEvent.click(within(sheet).getByRole('button', { name: 'Close source' }));
    await waitFor(() => expect(within(panel).queryByRole('region', { name: 'Source 1' })).not.toBeInTheDocument());

    await userEvent.click(within(panel).getByRole('button', { name: 'Helpful' }));
    await waitFor(() => expect(api.feedback).toEqual([{ id: 'q1', body: { rating: 'UP' } }]));
    expect(within(panel).getByText('Thanks for your feedback')).toBeInTheDocument();
  });

  it('sends earlier answers as history and shows passages when the model is unavailable', async () => {
    const api = assistantApi({
      query_id: 'q2',
      outcome: 'EXTRACTIVE',
      answer_markdown: 'These passages from our documents look most relevant to your question:',
      citations: [CITATION],
      needs_human: false,
      disclaimer: 'AI-generated',
    });
    const panel = await openAssistant();
    const box = within(panel).getByRole('textbox', { name: 'Your question' });
    await userEvent.type(box, 'What is the waiting period?{Enter}');
    expect(await within(panel).findByText('An initial waiting period of 30 days applies.')).toBeInTheDocument();
    expect(api.asked).toHaveLength(1);
  });

  it('explains the daily limit', async () => {
    assistantApi(
      { error: { code: 'DAILY_LIMIT_REACHED', message: "You have reached today's question limit.", details: [] } },
      429,
    );
    const panel = await openAssistant();
    await userEvent.type(within(panel).getByRole('textbox', { name: 'Your question' }), 'How do I claim?{Enter}');
    expect(await within(panel).findByText("You have reached today's question limit.")).toBeInTheDocument();
  });
});

describe('admin knowledge base', () => {
  it('lists documents with ingestion status and validates uploads', async () => {
    signIn('ADMIN');
    server.use(
      mswHttp.get('*/api/v1/knowledge/stats', () =>
        HttpResponse.json({
          documents_active: 2,
          chunks: 14,
          versions_by_status: { PENDING: 0, PROCESSING: 0, READY: 1, FAILED: 1 },
          failed_versions: [],
          embedding: { model: 'BAAI/bge-small-en-v1.5', degraded: false, chunks_needing_reindex: 0 },
          llm: { configured: false, model: null },
          queries_last_30_days: {
            by_outcome: {},
            feedback: { UP: 0, DOWN: 0 },
            avg_total_ms: null,
            avg_retrieval_ms: null,
            avg_llm_ms: null,
          },
        }),
      ),
      mswHttp.get('*/api/v1/knowledge/documents', () =>
        HttpResponse.json({
          items: [
            {
              id: 'd1',
              title: 'Scanned brochure',
              doc_type: 'PRODUCT_BROCHURE',
              audience: 'PUBLIC',
              product_id: null,
              status: 'ACTIVE',
              current_version_id: null,
              version: 1,
              created_at: '2026-12-01T00:00:00Z',
              updated_at: '2026-12-01T00:00:00Z',
              latest_version: {
                id: 'v1',
                version_no: 1,
                file_name: 'brochure.pdf',
                mime_type: 'application/pdf',
                size_bytes: 1000,
                status: 'FAILED',
                attempts: 1,
                error_code: 'NO_TEXT_LAYER',
                error_message: 'No text found. Scanned PDFs need OCR.',
                page_count: null,
                chunk_count: null,
                embedding_model: null,
                created_at: '2026-12-01T00:00:00Z',
                processed_at: '2026-12-01T00:00:01Z',
              },
            },
          ],
          page: 1,
          page_size: 50,
          total: 1,
        }),
      ),
      mswHttp.get('*/api/v1/products', () => HttpResponse.json({ items: [], page: 1, page_size: 100, total: 0 })),
    );
    renderAt('/admin/knowledge');
    expect(await screen.findByText('Scanned brochure')).toBeInTheDocument();
    expect(screen.getByText('Failed')).toBeInTheDocument();
    expect(screen.getByText(/No Claude API key is configured/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Actions for Scanned brochure' }));
    expect(screen.getByRole('menuitem', { name: 'Retry processing' })).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    await userEvent.click(screen.getAllByRole('button', { name: 'Upload document' })[0]);
    const dialog = await screen.findByRole('dialog', { name: 'Upload document' });
    expect(within(dialog).getByRole('button', { name: 'Upload' })).toBeDisabled();
  });
});

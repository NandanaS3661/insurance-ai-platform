// C-05 premium calculator: dynamic form, live re-pricing, eligibility, saving with an Idempotency-Key.
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http as mswHttp, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { server } from './msw';
import { VERSION } from './quoteForm.test';
import { renderAt, signIn } from './render';

const PRODUCT = {
  id: 'p1',
  code: 'DEMO-HLTH-BASIC',
  name: 'Demo Health Basic',
  line: 'HEALTH',
  short_description: 'Placeholder health product.',
  status: 'ACTIVE',
  current_version: { id: 'v1', version_no: 1, currency: 'INR', term_months: 12 },
  starting_from: null,
  version: VERSION,
};

const breakdown = (total: number) => ({
  lines: [
    { coverage_code: 'HOSP', sum_insured: 100000, base_rule_id: 'r1', base: total, adjustments: [], amount: total },
  ],
  product_adjustments: [],
  minimum_premium_applied: false,
  subtotal: total,
  taxes: [],
  total,
  currency: 'INR',
});

function api(eligible = true) {
  const estimates: unknown[] = [];
  const saves: { body: unknown; key: string | null }[] = [];
  server.use(
    mswHttp.get('*/api/v1/products/p1', () => HttpResponse.json(PRODUCT)),
    mswHttp.get('*/api/v1/users/me', () =>
      HttpResponse.json({ id: 'u1', full_name: 'Demo CLIENT', profile: { date_of_birth: '1990-04-12' } }),
    ),
    mswHttp.post('*/api/v1/products/p1/premium-estimate', async ({ request }) => {
      const body = (await request.json()) as { factors: { tobacco_user?: boolean } };
      estimates.push(body);
      const total = body.factors.tobacco_user ? 1875 : 1500;
      return HttpResponse.json({
        eligibility: eligible
          ? { eligible: true, failures: [] }
          : { eligible: false, failures: [{ rule_id: 'e1', code: 'AGE', message: 'Applicant age must be 18-65.' }] },
        premium: eligible ? breakdown(total) : null,
        is_estimate: true,
        product_version_id: 'v1',
      });
    }),
    mswHttp.post('*/api/v1/quotes', async ({ request }) => {
      saves.push({ body: await request.json(), key: request.headers.get('Idempotency-Key') });
      return HttpResponse.json(
        {
          id: 'q1',
          quote_number: 'Q-2026-0000001',
          total_premium: 1500,
          currency: 'INR',
          valid_until: '2026-05-12T00:00:00Z',
        },
        { status: 201 },
      );
    }),
  );
  return { estimates, saves };
}

describe('premium calculator', () => {
  it('prices live as answers change and saves the quote once', async () => {
    signIn('CLIENT');
    const calls = api();
    renderAt('/client/products/p1/quote');

    expect(await screen.findByRole('heading', { name: 'Calculate your premium' })).toBeInTheDocument();
    expect(screen.getByLabelText(/Date of birth/)).toHaveValue('1990-04-12'); // prefilled from the profile
    expect(screen.getByText('Answer the questions to see your price.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save this quote' })).toBeDisabled();

    const tobacco = screen.getByRole('group', { name: 'Uses tobacco *' });
    await userEvent.click(within(tobacco).getByRole('button', { name: 'No' }));
    expect(await screen.findByText('Eligible')).toBeInTheDocument();
    expect(await screen.findAllByText('₹1,500.00')).not.toHaveLength(0);
    expect(calls.estimates[0]).toMatchObject({
      applicant: { date_of_birth: '1990-04-12' },
      factors: { tobacco_user: false },
    });

    await userEvent.click(within(tobacco).getByRole('button', { name: 'Yes' }));
    await waitFor(() => expect(calls.estimates).toHaveLength(2));

    await userEvent.click(within(tobacco).getByRole('button', { name: 'No' }));
    const save = screen.getByRole('button', { name: 'Save this quote' });
    await waitFor(() => expect(save).toBeEnabled());
    await userEvent.click(save);
    expect(await screen.findAllByText('Quote Q-2026-0000001 saved')).toHaveLength(2); // inline confirmation + toast
    expect(calls.saves).toHaveLength(1);
    expect(calls.saves[0].key).toMatch(/^[0-9a-f-]{36}$/);
    expect(calls.saves[0].body).toMatchObject({
      product_id: 'p1',
      coverages: [{ coverage_code: 'HOSP', sum_insured: 100000 }],
    });
    expect(screen.getByRole('button', { name: 'Saved' })).toBeDisabled();
  });

  it('shows the reasons and hides the price when not eligible', async () => {
    signIn('CLIENT');
    api(false);
    renderAt('/client/products/p1/quote');
    const tobacco = await screen.findByRole('group', { name: 'Uses tobacco *' });
    await userEvent.click(within(tobacco).getByRole('button', { name: 'No' }));
    expect(await screen.findByText('Applicant age must be 18-65.')).toBeInTheDocument();
    expect(screen.queryByText('Total premium')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save this quote' })).toBeDisabled();
  });

  it('lets agents illustrate without saving', async () => {
    signIn('AGENT');
    api();
    renderAt('/agent/products/p1/quote');
    expect(await screen.findByRole('heading', { name: 'Illustrate a premium' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Save/ })).not.toBeInTheDocument();
  });
});

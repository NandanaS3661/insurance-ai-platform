// Admin screens: users (AD-02) and products (AD-05).
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http as mswHttp, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import { server } from './msw';
import { renderAt, signIn } from './render';

const USER = {
  id: 'u2',
  email: 'client.arjun@example.test',
  role: 'CLIENT',
  status: 'ACTIVE',
  full_name: 'Arjun Sample',
  must_change_password: false,
  created_at: '2026-11-01T10:00:00Z',
};

describe('user management', () => {
  it('lists users and shows the temporary password of a new user once', async () => {
    signIn('ADMIN');
    let createKey: string | null = null;
    server.use(
      mswHttp.get('*/api/v1/users', () => HttpResponse.json({ items: [USER], page: 1, page_size: 10, total: 1 })),
      mswHttp.post('*/api/v1/users', async ({ request }) => {
        createKey = request.headers.get('Idempotency-Key');
        const body = (await request.json()) as { email: string };
        return HttpResponse.json(
          { user: { ...USER, id: 'u3', email: body.email }, temporary_password: 'Temp-Pass-123456' },
          { status: 201 },
        );
      }),
    );
    renderAt('/admin/users');
    expect(await screen.findByText('Arjun Sample')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'New user' }));
    const dialog = await screen.findByRole('dialog', { name: 'New user' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create user' }));
    expect(await within(dialog).findByText('Enter a valid email')).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText(/Email/), 'New.Agent@Example.test');
    await userEvent.type(within(dialog).getByLabelText(/Full name/), 'New Agent');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create user' }));
    const shown = await screen.findByRole('dialog', { name: 'Temporary password' });
    expect(within(shown).getByDisplayValue('Temp-Pass-123456')).toBeInTheDocument();
    expect(within(shown).getByText(/new.agent@example.test/)).toBeInTheDocument();
    expect(createKey).toMatch(/^[0-9a-f-]{36}$/);
  });
});

describe('product management', () => {
  it('validates the product code before creating', async () => {
    signIn('ADMIN');
    server.use(
      mswHttp.get('*/api/v1/products', () => HttpResponse.json({ items: [], page: 1, page_size: 100, total: 0 })),
    );
    renderAt('/admin/products');
    await userEvent.click((await screen.findAllByRole('button', { name: 'New product' }))[0]);
    const dialog = await screen.findByRole('dialog', { name: 'New product' });
    await userEvent.type(within(dialog).getByLabelText(/Code/), 'x');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create and configure' }));
    expect(await within(dialog).findByText('3–30 capital letters, digits or hyphens')).toBeInTheDocument();
    expect(within(dialog).getByText('At least 10 characters')).toBeInTheDocument();
  });
});

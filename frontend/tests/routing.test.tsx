// Route guards and login flow (SDD §8.3, T-FE-01, T-FE-02).
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http as mswHttp, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import type { Role } from '../src/types/api';
import { server } from './msw';
import { emptyApis, renderAt, tokenFor } from './render';

const anonymous = () =>
  server.use(
    mswHttp.post('*/api/v1/auth/refresh', () =>
      HttpResponse.json(
        { error: { code: 'REFRESH_TOKEN_INVALID', message: 'no session', details: [] } },
        { status: 401 },
      ),
    ),
  );

const signedInAs = (role: Role, extra: Record<string, unknown> = {}) => {
  emptyApis();
  server.use(mswHttp.post('*/api/v1/auth/refresh', () => HttpResponse.json(tokenFor(role, extra))));
};

describe('route guards', () => {
  it('sends anonymous users to login with the requested page as next', async () => {
    anonymous();
    const router = renderAt('/admin');
    await screen.findByRole('heading', { name: 'Log in' });
    expect(router.state.location.pathname).toBe('/login');
    expect(router.state.location.search).toContain('next=%2Fadmin');
  });

  it('redirects a client who opens an admin page to the client area', async () => {
    signedInAs('CLIENT');
    const router = renderAt('/admin');
    await waitFor(() => expect(router.state.location.pathname).toBe('/client'));
    expect(await screen.findByText("You don't have access to that page.")).toBeInTheDocument();
  });

  it.each([
    ['CLIENT', '/client'],
    ['AGENT', '/agent'],
    ['ADMIN', '/admin'],
  ] as const)('lets a %s open %s', async (role, path) => {
    signedInAs(role);
    renderAt(path);
    expect(
      await screen.findByRole('heading', { name: /^Good (morning|afternoon|evening), Demo$/ }),
    ).toBeInTheDocument();
  });

  it('forces a password change before anything else', async () => {
    signedInAs('AGENT', { must_change_password: true });
    const router = renderAt('/agent');
    await waitFor(() => expect(router.state.location.pathname).toBe('/account/password'));
  });
});

describe('login page', () => {
  it('validates fields before calling the API', async () => {
    anonymous();
    renderAt('/login');
    await userEvent.click(await screen.findByRole('button', { name: 'Log in' }));
    expect(await screen.findByText('Email is required')).toBeInTheDocument();
    expect(screen.getByText('Password is required')).toBeInTheDocument();
  });

  it('shows a generic message for wrong credentials and redirects by role on success', async () => {
    anonymous();
    let attempts = 0;
    server.use(
      mswHttp.post('*/api/v1/auth/login', () => {
        attempts += 1;
        return attempts === 1
          ? HttpResponse.json(
              { error: { code: 'INVALID_CREDENTIALS', message: 'Invalid credentials.', details: [] } },
              { status: 401 },
            )
          : HttpResponse.json(tokenFor('AGENT'));
      }),
    );
    const router = renderAt('/login');
    await userEvent.type(await screen.findByLabelText('Email'), 'agent.priya@example.test');
    await userEvent.type(screen.getByLabelText('Password'), 'wrong-password');
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }));
    expect(await screen.findByText('Email or password is incorrect.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }));
    await waitFor(() => expect(router.state.location.pathname).toBe('/agent'));
  });
});

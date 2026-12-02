// Test harness: the real route tree with all providers, plus MSW helpers.
import { ThemeProvider } from '@mui/material';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import { http as mswHttp, HttpResponse } from 'msw';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { theme } from '../src/app/theme';
import { AuthProvider } from '../src/context/AuthContext';
import { ToastProvider } from '../src/context/ToastProvider';
import { routes } from '../src/routes/router';
import type { Role } from '../src/types/api';
import { server } from './msw';

export const tokenFor = (role: Role, extra: Record<string, unknown> = {}) => ({
  access_token: `token-${role}`,
  token_type: 'Bearer',
  expires_in: 900,
  user: { id: 'u1', role, full_name: `Demo ${role}`, must_change_password: false, ...extra },
});

export function signIn(role: Role, extra: Record<string, unknown> = {}) {
  server.use(mswHttp.post('*/api/v1/auth/refresh', () => HttpResponse.json(tokenFor(role, extra))));
}

export function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <ThemeProvider theme={theme}>
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <ToastProvider>
            <RouterProvider router={router} />
          </ToastProvider>
        </AuthProvider>
      </QueryClientProvider>
    </ThemeProvider>,
  );
  return router;
}

const page = (items: unknown[] = []) => ({ items, page: 1, page_size: 20, total: items.length });

/** Empty responses for the dashboard calls so role pages render without a backend. */
export function emptyApis() {
  server.use(
    mswHttp.get('*/api/v1/products', () => HttpResponse.json(page())),
    mswHttp.get('*/api/v1/quotes', () => HttpResponse.json(page())),
    mswHttp.get('*/api/v1/products/stats', () =>
      HttpResponse.json({
        products_by_status: { DRAFT: 0, ACTIVE: 1, INACTIVE: 0 },
        quotes_last_30_days: [],
        quotes_by_product: [],
      }),
    ),
    mswHttp.get('*/api/v1/users/stats', () =>
      HttpResponse.json({
        by_role: { CLIENT: 1, AGENT: 1, ADMIN: 1 },
        by_status: { ACTIVE: 3, LOCKED: 0, DISABLED: 0 },
        registrations_last_30_days: [],
      }),
    ),
  );
}

// API client behaviour (SDD §8.6, T-FE-03): bearer token, request id, single-flight refresh, error normalisation.
import { http as mswHttp, HttpResponse } from 'msw';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../src/services/errors';
import { http, registerSessionHandlers, setAccessToken } from '../src/services/http';
import { server } from './msw';

const session = (token: string) => ({
  access_token: token,
  token_type: 'Bearer',
  expires_in: 900,
  user: { id: 'u1', role: 'CLIENT', full_name: 'Arjun Sample', must_change_password: false },
});

describe('http client', () => {
  beforeEach(() => setAccessToken('expired-token'));

  it('sends the bearer token and a UUID request id', async () => {
    let seen: Headers | undefined;
    server.use(
      mswHttp.get('*/api/v1/ping', ({ request }) => {
        seen = request.headers;
        return HttpResponse.json({ ok: true });
      }),
    );
    await http.get('/ping');
    expect(seen?.get('authorization')).toBe('Bearer expired-token');
    expect(seen?.get('x-request-id')).toMatch(/^[0-9a-f-]{36}$/);
    expect(seen?.get('x-requested-with')).toBe('insurance-web');
  });

  it('refreshes once for parallel 401 TOKEN_EXPIRED responses and retries each request', async () => {
    let refreshCalls = 0;
    const onRefreshed = vi.fn();
    registerSessionHandlers({ onRefreshed, onExpired: vi.fn() });
    server.use(
      mswHttp.post('*/api/v1/auth/refresh', () => {
        refreshCalls += 1;
        return HttpResponse.json(session('fresh-token'));
      }),
      mswHttp.get('*/api/v1/data/:n', ({ request, params }) =>
        request.headers.get('authorization') === 'Bearer fresh-token'
          ? HttpResponse.json({ n: params.n })
          : HttpResponse.json({ error: { code: 'TOKEN_EXPIRED', message: 'expired', details: [] } }, { status: 401 }),
      ),
    );
    const results = await Promise.all([1, 2, 3].map((n) => http.get(`/data/${n}`)));
    expect(results.map((r) => r.data.n)).toEqual(['1', '2', '3']);
    expect(refreshCalls).toBe(1);
    expect(onRefreshed).toHaveBeenCalledTimes(1);
  });

  it('reports session expiry when the refresh fails', async () => {
    const onExpired = vi.fn();
    registerSessionHandlers({ onRefreshed: vi.fn(), onExpired });
    server.use(
      mswHttp.post('*/api/v1/auth/refresh', () =>
        HttpResponse.json({ error: { code: 'REFRESH_TOKEN_INVALID', message: 'x', details: [] } }, { status: 401 }),
      ),
      mswHttp.get('*/api/v1/secure', () =>
        HttpResponse.json({ error: { code: 'TOKEN_EXPIRED', message: 'expired', details: [] } }, { status: 401 }),
      ),
    );
    await expect(http.get('/secure')).rejects.toBeInstanceOf(ApiError);
    expect(onExpired).toHaveBeenCalledTimes(1);
  });

  it('normalises error bodies into ApiError with field errors', async () => {
    server.use(
      mswHttp.post('*/api/v1/things', () =>
        HttpResponse.json(
          {
            error: {
              code: 'VALIDATION_FAILED',
              message: 'invalid',
              details: [{ field: 'email', issue: 'bad email' }],
              request_id: 'r-1',
            },
          },
          { status: 422 },
        ),
      ),
    );
    const error = (await http.post('/things', {}).catch((e: unknown) => e)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(422);
    expect(error.fieldErrors()).toEqual({ email: 'bad email' });
    expect(error.requestId).toBe('r-1');
  });
});

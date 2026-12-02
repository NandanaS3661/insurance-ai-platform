// Axios client (SDD §8.6): bearer token from memory, X-Request-ID, single-flight token refresh, error normalisation.
import axios, { AxiosError, type AxiosRequestConfig, type InternalAxiosRequestConfig } from 'axios';
import type { TokenResponse } from '../types/api';
import { toApiError } from './errors';

export const API_BASE = '/api/v1';

let accessToken: string | null = null;
let refreshInFlight: Promise<TokenResponse> | null = null;
let onSessionRefreshed: ((t: TokenResponse) => void) | null = null;
let onSessionExpired: (() => void) | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function registerSessionHandlers(handlers: {
  onRefreshed: (t: TokenResponse) => void;
  onExpired: () => void;
}): void {
  onSessionRefreshed = handlers.onRefreshed;
  onSessionExpired = handlers.onExpired;
}

export function newRequestId(): string {
  return crypto.randomUUID();
}

/** A new key per user intent; reuse it when retrying the same submit (SDD §8.4). */
export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

export const http = axios.create({
  baseURL: API_BASE,
  withCredentials: true,
  headers: { 'X-Requested-With': 'insurance-web' },
});

http.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  config.headers.set('X-Request-ID', newRequestId());
  if (accessToken && !config.headers.has('Authorization')) {
    config.headers.set('Authorization', `Bearer ${accessToken}`);
  }
  return config;
});

/** POST /auth/refresh with the HttpOnly cookie. Concurrent callers share one request (single-flight). */
export function refreshSession(): Promise<TokenResponse> {
  if (!refreshInFlight) {
    refreshInFlight = axios
      .post<TokenResponse>(`${API_BASE}/auth/refresh`, null, {
        withCredentials: true,
        headers: { 'X-Requested-With': 'insurance-web', 'X-Request-ID': newRequestId() },
      })
      .then((res) => {
        setAccessToken(res.data.access_token);
        onSessionRefreshed?.(res.data);
        return res.data;
      })
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

type RetriableConfig = AxiosRequestConfig & { _retried?: boolean };

http.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config as RetriableConfig | undefined;
    const apiError = toApiError(error);
    const isAuthCall = config?.url?.startsWith('/auth/');
    if (apiError.status === 401 && apiError.code === 'TOKEN_EXPIRED' && config && !config._retried && !isAuthCall) {
      config._retried = true;
      try {
        const session = await refreshSession();
        config.headers = { ...(config.headers ?? {}), Authorization: `Bearer ${session.access_token}` };
        return http.request(config);
      } catch {
        setAccessToken(null);
        onSessionExpired?.();
        throw apiError;
      }
    }
    throw apiError;
  },
);

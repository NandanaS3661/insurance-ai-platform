import { AxiosError } from 'axios';
import type { ErrorBody, ErrorDetail } from '../types/api';

/** Normalised error for every API failure (SDD §1.5.3, §8.4). */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ErrorDetail[];
  readonly requestId: string | null;

  constructor(status: number, body: Partial<ErrorBody>) {
    super(body.message ?? 'Request failed.');
    this.name = 'ApiError';
    this.status = status;
    this.code = body.code ?? 'UNKNOWN_ERROR';
    this.details = body.details ?? [];
    this.requestId = body.request_id ?? null;
  }

  /** Field → message map for forms (422 responses). */
  fieldErrors(): Record<string, string> {
    const out: Record<string, string> = {};
    for (const d of this.details) {
      if (d.field && !(d.field in out)) out[d.field] = d.issue;
    }
    return out;
  }
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  if (error instanceof AxiosError) {
    if (error.response) {
      const data = error.response.data as { error?: Partial<ErrorBody> } | undefined;
      return new ApiError(error.response.status, data?.error ?? { message: error.message });
    }
    return new ApiError(0, { code: 'NETWORK_ERROR', message: 'Cannot reach the server. Check your connection.' });
  }
  return new ApiError(0, { code: 'UNKNOWN_ERROR', message: 'Something went wrong.' });
}

/** User-facing message for an error, following the standard behaviours in SDD §8.4. */
export function describeError(error: unknown): string {
  const e = toApiError(error);
  switch (e.status) {
    case 403:
      return e.code === 'PASSWORD_CHANGE_REQUIRED' ? e.message : "You don't have permission to do this.";
    case 404:
      return 'This item was not found or is not available to you.';
    case 429:
      return 'Too many requests. Please wait a moment and try again.';
    default:
      return e.status >= 500 ? 'The service is temporarily unavailable. Please try again.' : e.message;
  }
}

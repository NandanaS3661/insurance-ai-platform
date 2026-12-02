// Shared API types (SDD §1.5.2, §1.5.3, §2.8). Service-specific types are added per feature.

export type Role = 'CLIENT' | 'AGENT' | 'ADMIN';

export interface ErrorDetail {
  field?: string | null;
  issue: string;
}

export interface ErrorBody {
  code: string;
  message: string;
  details: ErrorDetail[];
  request_id: string | null;
}

export interface Page<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
}

/** User summary returned by ID-02 login / ID-03 refresh. */
export interface SessionUser {
  id: string;
  role: Role;
  full_name: string;
  must_change_password: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type: 'Bearer';
  expires_in: number;
  user: SessionUser;
}

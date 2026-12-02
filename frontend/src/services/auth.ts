// Identity endpoints used by the session (SDD §2.8: ID-02, ID-03, ID-04).
import type { TokenResponse } from '../types/api';
import { http, refreshSession } from './http';

export async function login(email: string, password: string): Promise<TokenResponse> {
  const res = await http.post<TokenResponse>('/auth/login', { email, password });
  return res.data;
}

export function refresh(): Promise<TokenResponse> {
  return refreshSession();
}

export async function logout(): Promise<void> {
  await http.post('/auth/logout');
}

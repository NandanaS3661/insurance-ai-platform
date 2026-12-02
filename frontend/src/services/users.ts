// Identity and User Service endpoints (SDD §2.8).
import type { Page, Role } from '../types/api';
import type { AuditEvent, ProfileUpdate, UserDetail, UserStats, UserStatus, UserSummary } from '../types/users';
import { http } from './http';

export async function getMe(): Promise<UserDetail> {
  return (await http.get<UserDetail>('/users/me')).data;
}

export async function updateMe(body: ProfileUpdate): Promise<UserDetail> {
  return (await http.patch<UserDetail>('/users/me', body)).data;
}

export async function changePassword(current_password: string, new_password: string): Promise<void> {
  await http.post('/auth/change-password', { current_password, new_password });
}

export async function logoutAll(): Promise<void> {
  await http.post('/auth/logout-all');
}

export interface UserFilters {
  role?: Role | '';
  status?: UserStatus | '';
  q?: string;
  page?: number;
  page_size?: number;
  sort?: string;
}

const clean = <T extends object>(params: T) =>
  Object.fromEntries(Object.entries(params).filter(([, v]) => v !== '' && v !== undefined));

export async function listUsers(filters: UserFilters = {}): Promise<Page<UserSummary>> {
  return (await http.get<Page<UserSummary>>('/users', { params: clean(filters) })).data;
}

export async function userStats(): Promise<UserStats> {
  return (await http.get<UserStats>('/users/stats')).data;
}

export async function getUser(id: string): Promise<UserDetail> {
  return (await http.get<UserDetail>(`/users/${id}`)).data;
}

export async function updateUser(id: string, body: ProfileUpdate): Promise<UserDetail> {
  return (await http.patch<UserDetail>(`/users/${id}`, body)).data;
}

export async function createUser(
  body: { email: string; role: Role; full_name: string; phone?: string | null },
  key: string,
): Promise<{ user: UserDetail; temporary_password: string | null }> {
  return (await http.post('/users', body, { headers: { 'Idempotency-Key': key } })).data;
}

export async function setUserStatus(id: string, status: 'ACTIVE' | 'DISABLED', reason: string, version: number) {
  return (await http.post<UserDetail>(`/users/${id}/status`, { status, reason, version })).data;
}

export async function unlockUser(id: string): Promise<UserDetail> {
  return (await http.post<UserDetail>(`/users/${id}/unlock`)).data;
}

export async function resetPassword(id: string): Promise<{ temporary_password: string }> {
  return (await http.post<{ temporary_password: string }>(`/users/${id}/reset-password`)).data;
}

export async function deleteUser(id: string, version: number): Promise<void> {
  await http.delete(`/users/${id}`, { params: { version } });
}

export type AuditService = 'users' | 'products';

export async function listAudit(
  service: AuditService,
  params: { page?: number; page_size?: number; action?: string; entity_id?: string } = {},
): Promise<Page<AuditEvent>> {
  return (await http.get<Page<AuditEvent>>(`/${service}/audit-events`, { params: clean(params) })).data;
}

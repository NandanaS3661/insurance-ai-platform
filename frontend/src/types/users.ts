// Identity and User Service types (SDD §2.8).
import type { Role } from './api';

export type UserStatus = 'ACTIVE' | 'LOCKED' | 'DISABLED';

export interface UserSummary {
  id: string;
  email: string;
  role: Role;
  status: UserStatus;
  full_name: string;
  must_change_password: boolean;
  created_at: string;
}

export interface Profile {
  phone: string | null;
  date_of_birth: string | null;
  address_line1: string | null;
  address_line2: string | null;
  city: string | null;
  state: string | null;
  postal_code: string | null;
  country_code: string | null;
}

export interface UserDetail extends UserSummary {
  profile: Profile;
  last_login_at: string | null;
  version: number;
  updated_at: string;
  deleted: boolean;
}

export type ProfileUpdate = Partial<Profile> & { full_name?: string; version: number };

export interface UserStats {
  by_role: Record<Role, number>;
  by_status: Record<UserStatus, number>;
  registrations_last_30_days: { date: string; count: number }[];
}

export interface AuditEvent {
  id: string;
  occurred_at: string;
  actor_id: string | null;
  actor_role: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  metadata: Record<string, unknown>;
  request_id?: string | null;
}

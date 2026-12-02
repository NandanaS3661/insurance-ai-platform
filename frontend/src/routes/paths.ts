import type { Role } from '../types/api';

/** Home route of each role area (SDD §8.3). */
export const ROLE_HOME: Record<Role, string> = {
  CLIENT: '/client',
  AGENT: '/agent',
  ADMIN: '/admin',
};

export const PATHS = {
  home: '/',
  login: '/login',
  changePassword: '/account/password',
} as const;

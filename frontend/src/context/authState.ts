import { createContext } from 'react';
import type { SessionUser } from '../types/api';

export type SessionStatus = 'loading' | 'authenticated' | 'anonymous';

export interface AuthState {
  status: SessionStatus;
  user: SessionUser | null;
  /** Set when the session ended because a refresh failed (shown on the login page). */
  expired: boolean;
  login: (email: string, password: string) => Promise<SessionUser>;
  logout: () => Promise<void>;
  /** Used after a password change or profile update. */
  updateUser: (user: SessionUser) => void;
}

export const AuthContext = createContext<AuthState | null>(null);

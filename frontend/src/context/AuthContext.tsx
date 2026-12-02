import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import * as authApi from '../services/auth';
import { registerSessionHandlers, setAccessToken } from '../services/http';
import type { SessionUser, TokenResponse } from '../types/api';

import { AuthContext, type AuthState, type SessionStatus } from './authState';

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<SessionStatus>('loading');
  const [user, setUser] = useState<SessionUser | null>(null);
  const [expired, setExpired] = useState(false);

  const applySession = useCallback((t: TokenResponse) => {
    setAccessToken(t.access_token);
    setUser(t.user);
    setStatus('authenticated');
    setExpired(false);
  }, []);

  const clearSession = useCallback((wasExpired: boolean) => {
    setAccessToken(null);
    setUser(null);
    setStatus('anonymous');
    setExpired(wasExpired);
  }, []);

  useEffect(() => {
    registerSessionHandlers({ onRefreshed: applySession, onExpired: () => clearSession(true) });
    // Restore the session from the HttpOnly refresh cookie on start-up (WF-X01).
    authApi
      .refresh()
      .then(applySession)
      .catch(() => clearSession(false));
  }, [applySession, clearSession]);

  const value = useMemo<AuthState>(
    () => ({
      status,
      user,
      expired,
      login: async (email, password) => {
        const session = await authApi.login(email, password);
        applySession(session);
        return session.user;
      },
      logout: async () => {
        try {
          await authApi.logout();
        } finally {
          clearSession(false);
        }
      },
      updateUser: (u) => setUser(u),
    }),
    [status, user, expired, applySession, clearSession],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

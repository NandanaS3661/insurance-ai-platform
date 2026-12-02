// Route protection (SDD §8.3). UX only — every API enforces permissions on the server (SDD §12).
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { PageSkeleton } from '../components/feedback/PageSkeleton';
import { useAuth } from '../hooks/useAuth';
import type { Role } from '../types/api';
import { PATHS, ROLE_HOME } from './paths';

export function RequireAuth() {
  const { status, user, expired } = useAuth();
  const location = useLocation();
  if (status === 'loading') return <PageSkeleton />;
  if (status === 'anonymous' || !user) {
    const params = new URLSearchParams({ next: location.pathname + location.search });
    if (expired) params.set('reason', 'session_expired');
    return <Navigate to={`${PATHS.login}?${params.toString()}`} replace />;
  }
  if (user.must_change_password && location.pathname !== PATHS.changePassword) {
    return <Navigate to={PATHS.changePassword} replace />;
  }
  return <Outlet />;
}

export function RequireRole({ role }: { role: Role }) {
  const { user } = useAuth();
  if (!user) return null;
  if (user.role !== role) {
    return <Navigate to={ROLE_HOME[user.role]} replace state={{ notAllowed: true }} />;
  }
  return <Outlet />;
}

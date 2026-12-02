// Role area layouts (SDD §8.3).
import { Outlet } from 'react-router-dom';
import { AssistantLauncher } from '../../features/knowledge-assistant/AssistantLauncher';
import { AppShell } from './AppShell';
import { ADMIN_NAV, AGENT_NAV, CLIENT_NAV } from './navigation';

export function ClientLayout() {
  return (
    <AppShell title="Client" nav={CLIENT_NAV}>
      <Outlet />
      <AssistantLauncher />
    </AppShell>
  );
}

export function AgentLayout() {
  return (
    <AppShell title="Agent" nav={AGENT_NAV}>
      <Outlet />
    </AppShell>
  );
}

export function AdminLayout() {
  return (
    <AppShell title="Admin" nav={ADMIN_NAV}>
      <Outlet />
    </AppShell>
  );
}

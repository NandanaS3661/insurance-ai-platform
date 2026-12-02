import AssessmentIcon from '@mui/icons-material/Assessment';
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome';
import DashboardIcon from '@mui/icons-material/Dashboard';
import HistoryIcon from '@mui/icons-material/History';
import Inventory2Icon from '@mui/icons-material/Inventory2';
import PeopleIcon from '@mui/icons-material/People';
import PersonIcon from '@mui/icons-material/Person';
import ReceiptLongIcon from '@mui/icons-material/ReceiptLong';
import StorefrontIcon from '@mui/icons-material/Storefront';
import type { NavItem } from './AppShell';

// Navigation lists only screens that exist; items are added as each screen ships (SDD §8.3).
export const CLIENT_NAV: NavItem[] = [
  { label: 'Dashboard', to: '/client', end: true, icon: <DashboardIcon /> },
  { label: 'Products', to: '/client/products', icon: <StorefrontIcon /> },
  { label: 'My quotes', to: '/client/quotes', icon: <ReceiptLongIcon /> },
  { label: 'Profile', to: '/client/profile', icon: <PersonIcon /> },
];
export const AGENT_NAV: NavItem[] = [
  { label: 'Dashboard', to: '/agent', end: true, icon: <DashboardIcon /> },
  { label: 'Products', to: '/agent/products', icon: <StorefrontIcon /> },
  { label: 'Profile', to: '/agent/profile', icon: <PersonIcon /> },
];
export const ADMIN_NAV: NavItem[] = [
  { label: 'Dashboard', to: '/admin', end: true, icon: <AssessmentIcon /> },
  { label: 'Users', to: '/admin/users', icon: <PeopleIcon /> },
  { label: 'Products', to: '/admin/products', icon: <Inventory2Icon /> },
  { label: 'AI knowledge', to: '/admin/knowledge', icon: <AutoAwesomeIcon /> },
  { label: 'Audit log', to: '/admin/audit', icon: <HistoryIcon /> },
  { label: 'Profile', to: '/admin/profile', icon: <PersonIcon /> },
];

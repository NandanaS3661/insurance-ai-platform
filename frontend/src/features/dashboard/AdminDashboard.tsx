// AD-01 Admin dashboard (SDD §8.8): each card loads independently, so one failing service doesn't blank the page.
import AdminPanelSettingsIcon from '@mui/icons-material/AdminPanelSettings';
import BadgeIcon from '@mui/icons-material/Badge';
import BlockIcon from '@mui/icons-material/Block';
import Inventory2Icon from '@mui/icons-material/Inventory2';
import PeopleIcon from '@mui/icons-material/People';
import ReceiptLongIcon from '@mui/icons-material/ReceiptLong';
import {
  Box,
  Card,
  CardContent,
  Grid,
  LinearProgress,
  Skeleton,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material';
import { useQuery } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import { BarChart } from '../../components/data/BarChart';
import { lastNDays } from '../../utils/series';
import { SegmentBar } from '../../components/data/SegmentBar';
import { StatCard } from '../../components/data/StatCard';
import { ErrorAlert } from '../../components/feedback/ErrorAlert';
import { useAuth } from '../../hooks/useAuth';
import { productStats } from '../../services/products';
import { userStats } from '../../services/users';
import { Greeting } from './Greeting';

function Panel({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <Card sx={{ height: '100%' }}>
      <CardContent>
        <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
          <Typography variant="h6" component="h2">
            {title}
          </Typography>
          {action}
        </Stack>
        {children}
      </CardContent>
    </Card>
  );
}

export function AdminDashboard() {
  const { user } = useAuth();
  const users = useQuery({ queryKey: ['users', 'stats'], queryFn: userStats });
  const products = useQuery({ queryKey: ['products', 'stats'], queryFn: productStats });

  const u = users.data;
  const p = products.data;
  const quotes30 = p ? p.quotes_last_30_days.reduce((s, d) => s + d.count, 0) : undefined;
  const totalUsers = u ? Object.values(u.by_role).reduce((s, n) => s + n, 0) : undefined;
  const maxByProduct = Math.max(1, ...(p?.quotes_by_product.map((x) => x.count) ?? [1]));

  return (
    <>
      <Greeting name={user?.full_name ?? ''} subtitle="Platform health and activity across users and products." />
      <Grid container spacing={3} sx={{ mb: 3 }}>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <StatCard
            label="Users"
            value={totalUsers}
            icon={<PeopleIcon />}
            to="/admin/users"
            hint={u && `${u.by_role.CLIENT} clients`}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <StatCard
            label="Agents"
            value={u?.by_role.AGENT}
            icon={<BadgeIcon />}
            accent="secondary.main"
            to="/admin/users"
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <StatCard
            label="Active products"
            value={p?.products_by_status.ACTIVE}
            icon={<Inventory2Icon />}
            accent="#7c3aed"
            to="/admin/products"
            hint={p && `${p.products_by_status.DRAFT} in draft`}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, md: 3 }}>
          <StatCard label="Quotes (30 days)" value={quotes30} icon={<ReceiptLongIcon />} accent="#d97706" />
        </Grid>
      </Grid>

      <Grid container spacing={3}>
        <Grid size={{ xs: 12, md: 8 }}>
          <Panel
            title="Quotes per day"
            action={
              <Typography variant="caption" color="text.secondary">
                Last 30 days
              </Typography>
            }
          >
            {products.isError ? (
              <ErrorAlert error={products.error} onRetry={() => products.refetch()} title="Product service" />
            ) : p ? (
              <BarChart title="Quotes per day" data={lastNDays(p.quotes_last_30_days)} height={180} />
            ) : (
              <Skeleton variant="rounded" height={180} />
            )}
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          <Panel title="Users">
            {users.isError ? (
              <ErrorAlert error={users.error} onRetry={() => users.refetch()} title="Identity service" />
            ) : u ? (
              <Stack spacing={3}>
                <Box>
                  <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                    By role
                  </Typography>
                  <SegmentBar
                    label="Users by role"
                    segments={[
                      { label: 'Clients', value: u.by_role.CLIENT, color: '#0b4f8a' },
                      { label: 'Agents', value: u.by_role.AGENT, color: '#0f766e' },
                      { label: 'Admins', value: u.by_role.ADMIN, color: '#7c3aed' },
                    ]}
                  />
                </Box>
                <Box>
                  <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                    By status
                  </Typography>
                  <SegmentBar
                    label="Users by status"
                    segments={[
                      { label: 'Active', value: u.by_status.ACTIVE, color: '#16a34a' },
                      { label: 'Locked', value: u.by_status.LOCKED, color: '#d97706' },
                      { label: 'Disabled', value: u.by_status.DISABLED, color: '#dc2626' },
                    ]}
                  />
                </Box>
                <Stack direction="row" spacing={2}>
                  <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
                    <AdminPanelSettingsIcon fontSize="small" color="action" />
                    <Typography variant="body2">
                      {u.registrations_last_30_days.reduce((s, d) => s + d.count, 0)} sign-ups (30 days)
                    </Typography>
                  </Stack>
                  {u.by_status.LOCKED + u.by_status.DISABLED > 0 && (
                    <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
                      <BlockIcon fontSize="small" color="warning" />
                      <RouterLink to="/admin/users">Review blocked users</RouterLink>
                    </Stack>
                  )}
                </Stack>
              </Stack>
            ) : (
              <Skeleton variant="rounded" height={160} />
            )}
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, md: 7 }}>
          <Panel title="Quotes by product">
            {p && p.quotes_by_product.length > 0 ? (
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Product</TableCell>
                    <TableCell sx={{ width: '45%' }}>Quotes</TableCell>
                    <TableCell align="right">Used</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {p.quotes_by_product.map((row) => (
                    <TableRow key={row.product_id} hover>
                      <TableCell>
                        <RouterLink to={`/admin/products?focus=${row.product_id}`}>{row.name}</RouterLink>
                      </TableCell>
                      <TableCell>
                        <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                          <LinearProgress
                            variant="determinate"
                            value={(row.count / maxByProduct) * 100}
                            sx={{ flex: 1, height: 8, borderRadius: 4 }}
                            aria-hidden
                          />
                          <Typography variant="body2" sx={{ minWidth: 28, textAlign: 'right' }}>
                            {row.count}
                          </Typography>
                        </Stack>
                      </TableCell>
                      <TableCell align="right">{row.accepted}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : p ? (
              <Typography color="text.secondary">No quotes yet.</Typography>
            ) : (
              <Skeleton variant="rounded" height={120} />
            )}
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, md: 5 }}>
          <Panel title="Products by status">
            {p ? (
              <SegmentBar
                label="Products by status"
                segments={[
                  { label: 'Active', value: p.products_by_status.ACTIVE, color: '#16a34a' },
                  { label: 'Draft', value: p.products_by_status.DRAFT, color: '#64748b' },
                  { label: 'Inactive', value: p.products_by_status.INACTIVE, color: '#d97706' },
                ]}
              />
            ) : (
              <Skeleton variant="rounded" height={60} />
            )}
          </Panel>
        </Grid>
      </Grid>
    </>
  );
}

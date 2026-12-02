// Route tree (SDD §8.3). Admin screens load on demand so clients never download them.
import { createBrowserRouter, type RouteObject } from 'react-router-dom';
import { AdminLayout, AgentLayout, ClientLayout } from '../components/layout/RoleLayouts';
import { PublicLayout } from '../components/layout/PublicLayout';
import { ChangePasswordPage } from '../features/auth/ChangePasswordPage';
import { LoginPage } from '../features/auth/LoginPage';
import { AgentDashboard } from '../features/dashboard/AgentDashboard';
import { ClientDashboard } from '../features/dashboard/ClientDashboard';
import { ProductCataloguePage } from '../features/products/ProductCataloguePage';
import { ProductDetailsPage } from '../features/products/ProductDetailsPage';
import { ProfilePage } from '../features/profile/ProfilePage';
import { QuoteBuilderPage } from '../features/quotes/QuoteBuilderPage';
import { QuotesPage } from '../features/quotes/QuotesPage';
import { HomePage } from '../pages/HomePage';
import { NotFoundPage } from '../pages/NotFoundPage';
import { RequireAuth, RequireRole } from './guards';

export const routes: RouteObject[] = [
  {
    element: <PublicLayout />,
    children: [
      { path: '/', element: <HomePage /> },
      { path: '/products', element: <ProductCataloguePage mode="public" /> },
      { path: '/products/:productId', element: <ProductDetailsPage mode="public" /> },
      { path: '/login', element: <LoginPage /> },
    ],
  },
  {
    element: <RequireAuth />,
    children: [
      { element: <PublicLayout />, children: [{ path: '/account/password', element: <ChangePasswordPage /> }] },
      {
        element: <RequireRole role="CLIENT" />,
        children: [
          {
            path: '/client',
            element: <ClientLayout />,
            children: [
              { index: true, element: <ClientDashboard /> },
              { path: 'products', element: <ProductCataloguePage mode="client" /> },
              { path: 'products/:productId', element: <ProductDetailsPage mode="client" /> },
              { path: 'products/:productId/quote', element: <QuoteBuilderPage mode="client" /> },
              { path: 'quotes', element: <QuotesPage /> },
              { path: 'profile', element: <ProfilePage /> },
            ],
          },
        ],
      },
      {
        element: <RequireRole role="AGENT" />,
        children: [
          {
            path: '/agent',
            element: <AgentLayout />,
            children: [
              { index: true, element: <AgentDashboard /> },
              { path: 'products', element: <ProductCataloguePage mode="agent" /> },
              { path: 'products/:productId', element: <ProductDetailsPage mode="agent" /> },
              { path: 'products/:productId/quote', element: <QuoteBuilderPage mode="agent" /> },
              { path: 'profile', element: <ProfilePage /> },
            ],
          },
        ],
      },
      {
        element: <RequireRole role="ADMIN" />,
        children: [
          {
            path: '/admin',
            element: <AdminLayout />,
            children: [
              {
                index: true,
                lazy: () =>
                  import('../features/dashboard/AdminDashboard').then((m) => ({ Component: m.AdminDashboard })),
              },
              {
                path: 'users',
                lazy: () => import('../features/users/UsersPage').then((m) => ({ Component: m.UsersPage })),
              },
              {
                path: 'users/:userId',
                lazy: () => import('../features/users/UserDetailPage').then((m) => ({ Component: m.UserDetailPage })),
              },
              {
                path: 'products',
                lazy: () =>
                  import('../features/admin-products/ProductsAdminPage').then((m) => ({
                    Component: m.ProductsAdminPage,
                  })),
              },
              {
                path: 'products/:productId/versions/:versionId',
                lazy: () =>
                  import('../features/admin-products/ProductEditorPage').then((m) => ({
                    Component: m.ProductEditorPage,
                  })),
              },
              {
                path: 'knowledge',
                lazy: () =>
                  import('../features/knowledge-admin/KnowledgeBasePage').then((m) => ({
                    Component: m.KnowledgeBasePage,
                  })),
              },
              {
                path: 'audit',
                lazy: () => import('../features/audit/AuditPage').then((m) => ({ Component: m.AuditPage })),
              },
              { path: 'profile', element: <ProfilePage /> },
            ],
          },
        ],
      },
    ],
  },
  { path: '*', element: <NotFoundPage /> },
];

export function createRouter() {
  return createBrowserRouter(routes);
}

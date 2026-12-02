# Frontend (React + Vite + TypeScript)

SDD §8. One app with three role areas (`/client`, `/agent`, `/admin`) guarded by role; every permission is still
enforced by the backend.

```bash
npm ci
npm run dev        # http://localhost:5173 — proxies /api to the gateway (VITE_API_PROXY_TARGET, default :8080)
npm run build      # production bundle in dist/ (served by nginx in the frontend container)
npm test           # Vitest + Testing Library + MSW
npm run lint && npm run typecheck && npm run format:check
```

| Folder | Purpose |
|---|---|
| `src/app` | App root, theme, query client |
| `src/routes` | Route tree, guards (`RequireAuth`, `RequireRole`), role home paths |
| `src/services` | Axios client (bearer token in memory, X-Request-ID, single-flight refresh), error normalisation, API calls |
| `src/context`, `src/hooks` | Session state (`AuthProvider`, `useAuth`) |
| `src/components` | Shared layout (AppShell, role layouts) and feedback components |
| `src/features/<area>` | Screens per feature (auth so far; client/agent/admin areas follow in Phase 4) |
| `src/pages` | Home, not-found, role landing |
| `tests` | Unit/component tests; Playwright end-to-end tests are added in Phase 6 |

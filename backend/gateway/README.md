# API gateway (Nginx)

Single entry point (SDD §1.1, §12.3, §12.7). Configuration: `nginx.conf` (logging, correlation id, rate-limit
zones) and `conf.d/gateway.conf` (routing table, upload limits, security headers).

- Routes each `/api/v1/<prefix>` to its owning service; `/internal/*` and unknown `/api/*` paths return 404.
- Creates or forwards `X-Request-ID` (UUID) and returns it on every response.
- Body limit 1 MB, 12 MB on the two document-upload routes.
- Rate limits per IP: login 10/min, register ≈5/hour, refresh 30/min, AI messages 20/min, uploads 30/min, other API
  300/min → 429.
- Serves pre-signed document downloads at `/application-documents/...` and `/claim-documents/...` (GET only).
- Everything else goes to the frontend container.

Tests: `python -m pytest backend/gateway/tests` — static checks of the configuration always run; live checks
run when `GATEWAY_URL` is set (e.g. `GATEWAY_URL=http://localhost:8080` with the Compose stack running).

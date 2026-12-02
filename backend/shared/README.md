# insurance_shared

Shared library installed by every service (`pip install backend/shared`, editable in development).

| Subpackage | Contents | SDD |
|---|---|---|
| `common` | `ServiceSettings`, standard errors + handlers, `Database`/sessions, pagination + sorting, idempotency keys, audit records, transactional outbox + dispatcher, `ServiceClient` (retries, circuit breaker, error mapping), state-machine helper, health endpoints, `create_service_app`, technical-table DDL | §1.5, §11 |
| `security` | `JwtVerifier` (RS256 + JWKS cache), `require_roles`, `require_scope`, `public_endpoint`, `ServiceTokenProvider` | §12 |
| `logging` | JSON log formatter, request-id / user context, redaction of personal data and tokens | §1.5.6, §12.6 |
| `schemas` | Error/page models, roles, document types, event envelope | §1.5.3, §11.6 |
| `testing` | Test keys/tokens, temporary databases, Alembic helpers (tests only) | §13 |

Every route must declare `require_roles(...)`, `require_scope(...)` or `public_endpoint`;
`route_auth_report(app)` lists any route that does not, and each service has a test asserting the list is empty.

Tests: `cd backend/shared && python -m pytest` (needs PostgreSQL, see root README).

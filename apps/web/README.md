# AgentForge web (apps/web)

Next.js 15 (App Router) · React 19 · TypeScript (strict) · Tailwind v4 · TanStack Query. The UI is **never** the authorization layer: the API enforces roles, tenant isolation and approval binding; the UI only mirrors them to hide controls and explain refusals.

## Run

```powershell
# repo root: scripts/setup.ps1 creates venvs; for the web app:
cd apps/web
npm ci
cp .env.example .env.local      # then edit (see below)
npm run dev                     # http://localhost:3000
```
API (separate terminal; Postgres via `scripts/dev-db.ps1`): `python -m uvicorn agentforge.main:create_app --factory --port 8000` from `apps/api` with `ENVIRONMENT=local`, `DEV_AUTH_ENABLED=true`.

Scripts: `npm run lint` · `npm run typecheck` · `npm test` · `npm run build` · `npm run gen:api` (regenerates `src/lib/api/schema.d.ts` from `openapi.json`; commit the result).

> OneDrive note: keep `node_modules` and `.next` outside OneDrive via junctions (here: `C:\\Users\\<you>\\.agentforge\\web_node_modules` and `web_next`, plus a `.agentforge\\node_modules` junction so Next can resolve `react` from `.next`). `npm ci` replaces a `node_modules` junction with a real folder; move it back and re-link afterwards. Avoid `%LOCALAPPDATA%` if your shell is sandboxed (path virtualization breaks module resolution).

## Environment (server-side unless noted; see `.env.example`)
| Variable | Purpose |
|---|---|
| `API_BASE_URL` | FastAPI base URL (no `/api/v1`). |
| `ENABLE_DEV_LOGIN` | `true` enables `/login` dev form. **Refused whenever `NODE_ENV=production`**, so it only works under `next dev`. |
| `DEV_AUTH_SECRET` | HS256 secret shared with the API's dev verifier (min 16 chars). Server-only. |
| `DEV_AUTH_ISSUER` | Token issuer (default `agentforge-dev`). |
| `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_REDIRECT_URI`, `OIDC_CLIENT_SECRET`, `OIDC_SCOPES`, `OIDC_AUDIENCE` | Production sign-in (authorization code + PKCE S256). **UNVERIFIED against a live IdP** — unit-tested helpers only. |
| `APP_ORIGIN` | Externally visible origin, for the CSRF Origin check behind a proxy. |
| `NEXT_PUBLIC_APP_NAME` | Public display name (the only `NEXT_PUBLIC_` variable; never put secrets in `NEXT_PUBLIC_*`). |

The dev token carries `sub`, `email`, `email_verified: true` (the API rejects tokens whose `email_verified` is not exactly `true`), `name`, `iss`, `iat`, `exp` (1 h).

## Security design (BFF)
- The browser never holds an access token or any Salesforce token. The token lives in an **httpOnly, SameSite=Lax** cookie (`__Host-af_session`, Secure, in production). Browser calls go to `/api/proxy/*`, which attaches `Authorization` server-side and forwards to `${API_BASE_URL}/api/v1/*`.
- Proxy allow-lists headers both ways (request: `x-organization-id`, `idempotency-key`, `content-type`; response: content type/disposition/length, `x-request-id`, `retry-after`), strips upstream `Set-Cookie`, rejects path traversal, streams bodies (ZIP downloads).
- CSRF: every state-changing request needs `X-Requested-With: agentforge` **and** an `Origin` equal to this app's origin.
- Mutations carry an `Idempotency-Key`, reused on network/5xx retries and renewed on success/4xx.
- Server strings (uploaded documents, org metadata, audit payloads) are always rendered as text; `dangerouslySetInnerHTML` is lint-banned.
- CSP and security headers are set in `next.config.ts`. Known limitation: production CSP still allows `'unsafe-inline'` scripts (Next inline bootstrap); a nonce-based CSP is a follow-up.
- Theme uses a cookie read in the root layout (no inline script).

## Screens
Dashboard · Clients (+ Salesforce connections: connect/discover/inventory/deploy-enabled/disconnect) · Projects and the project workspace (Requirements → Spec → Package → Validation → Tests → Deployments) · **Deployment detail / approval** (timeline, binding card, blockers, production safeguards, attempts and pre-flight, Submit/Approve/Reject/Revoke/Execute/Reconcile dialogs that restate the bound checksum, org and connection; production requires typing the org name) · Approvals inbox · Deployments list · Jobs · Audit log (Owner/Admin) · Settings (org, members & invitations, tenant policy (Owner), role matrix).

## Known limitations / gaps
- No list-jobs endpoint in the API: the Jobs indicator/page track jobs started from this browser (localStorage, per org) plus dashboard counters.
- Most statuses are plain strings in OpenAPI; status mapping is verified against `domain/enums.py` values in tests.
- Not exercised end-to-end against a live API/Salesforce org or IdP in the authoring environment unless stated in the hand-off report.

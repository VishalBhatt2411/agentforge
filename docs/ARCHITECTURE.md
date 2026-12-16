# AgentForge — Architecture

## 1. System context
```
 Browser (Next.js) ──HTTPS/OIDC bearer──► API (FastAPI)  ──► PostgreSQL 16 (RLS)  ◄── Worker(s)
                                           │  ▲                    ▲                    │
                                           │  └ enqueue jobs ──────┘ (jobs table)       ├─► Salesforce (OAuth/REST/Tooling)
                                           ▼                                            ├─► sf CLI (isolated workspace)
                                  Object storage (packages, logs)                       └─► LLM provider (structured output)
```
Two deployables share one codebase (`agentforge`): **API** (`uvicorn agentforge.main:app`) and **Worker** (`python -m agentforge.worker`).

## 2. Layering (apps/api/src/agentforge)
| Layer | Contents | May import |
|---|---|---|
| `domain/` | enums, role→permission matrix, state machines, approval-binding policy, environment policy, canonical spec models, checksum | stdlib, pydantic |
| `core/` | settings, DB engine + tenant context, errors, logging/redaction, security (JWT, crypto), request context | domain |
| `modules/<context>/` | `models.py` (SQLAlchemy), `schemas.py` (Pydantic), `repository.py`, `service.py`, `router.py` | core, domain, ports |
| `integrations/` | adapters implementing ports: `salesforce/*`, `ai/*`, `storage/*`, `kms/*` | core, domain |
| `templates/` | registry, sandboxed renderer, package builder | core, domain |
| `worker/` | queue loop, handlers (thin; call services) | everything |
Bounded contexts: `tenancy` (orgs, members, policy, invitations), `audit`, `clients`, `salesforce` (connections, discovery), `projects`
(projects, requirements), `design` (analysis, specs), `generation` (templates, packages, artifacts), `validation`, `testing`,
`deployments` (deployments, attempts, approvals), `jobs`, `reports`, `dashboard`.

## 3. Multi-tenancy & RLS (ADR-0006)
- Every tenant-owned table has `organization_id` (+ composite FKs `(organization_id, id)` where a child references a tenant parent, so
  cross-tenant parent/child links are impossible at the DB level).
- Roles: `agentforge_owner` (migrations; table owner), `agentforge_app` (API; `NOBYPASSRLS`), `agentforge_worker` (worker; `NOBYPASSRLS`,
  additional policy on `jobs` only to claim work across tenants).
- Each request opens one transaction and runs `set_config('app.current_org', …, true)` and `set_config('app.current_user', …, true)`
  (transaction-local). Policies: `organization_id = app_current_org()`; all tenant tables `FORCE ROW LEVEL SECURITY`.
- Bootstrap operations that legitimately cross tenants are `SECURITY DEFINER` functions with fixed `search_path`:
  `af_upsert_user`, `af_create_organization`, `af_accept_invitations`.
- Authorization is layered: (1) JWT valid → (2) active membership in `X-Organization-Id` → (3) permission via matrix → (4) resource
  fetched through tenant-scoped session (RLS) → (5) state-machine guard.

## 4. Auth (ADR-0004)
OIDC bearer JWT validated against issuer JWKS (RS256/ES256, audience, expiry, issuer). Users are keyed by `auth_subject`. Local dev
only: `ENVIRONMENT=local` + `DEV_AUTH_ENABLED=true` accepts HS256 tokens minted by `scripts/dev_token.py`; the settings validator
**refuses** to start with dev auth enabled when `ENVIRONMENT != local`. MFA/session lifetime delegated to the IdP.

## 5. Secrets & crypto (ADR-0005)
`KeyProvider` port: `generate_data_key()` / `decrypt_data_key()`. Local provider wraps data keys with an AES-256-GCM master key from
`MASTER_KEY` (32-byte base64) — dev/test only; production uses the KMS adapter (AWS KMS). Token blobs = AES-GCM(data key) with AAD =
connection id; stored as `bytea` envelope `{v, wrapped_key, nonce, ciphertext}`. Decryption only inside `SalesforceTokenVault`.
`SecretStr` everywhere; log redaction filter scrubs bearer/refresh/access tokens and `sid`/`SF_ACCESS_TOKEN` patterns.

## 6. Job system (ADR-0003)
`jobs` table: `id, organization_id, job_type, queue, status(queued|running|completed|failed|cancelled), payload, result, error,
attempts, max_attempts, run_after, locked_by, locked_at, heartbeat_at, idempotency_key, correlation_id`.
Claim: `UPDATE … WHERE id = (SELECT id … WHERE status='queued' AND run_after<=now() ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)`.
Stale-lock reaper requeues jobs whose heartbeat expired **only for job types flagged `safe_to_requeue`**; deployment jobs are never
blindly requeued — they move to `failed(needs_reconciliation)` and a reconcile step checks the remote Salesforce job state.
`job_events` give progress rows for `GET /jobs/{id}/events`. A `JobQueue` port allows a future Celery/SQS adapter.

## 7. Generation pipeline (Doc 1 §10, Doc 2 §4)
1. **Extraction** (LLM, schema-bound) → `requirement.json` (+ ambiguities).
2. **Architecture** (LLM-assisted + **rule engine**) → canonical `agent_spec` (Salesforce-neutral, `schema_version`).
3. **Template planning** — pick active, **compatible, verification-eligible** template set for `(agent_family, api_version)`.
4. **Rendering** — sandboxed Jinja2 (`StrictUndefined`, no filesystem/attr escape), deterministic ordering, LF line endings, no timestamps →
   `package` with per-file SHA-256 and a canonical `package_checksum`.
Prompts: `agentforge/integrations/ai/prompts/<stage>.v<N>.md` + JSON schemas; each call records provider/model/prompt version/input hash/output
hash in `ai_calls`. Output validated with Pydantic/JSON Schema; ≤2 repair retries then fail the job.
Untrusted content (documents, metadata descriptions) is passed only inside delimited data blocks; the system prompt states the data is not
instructions; the schema constrains output so injected instructions cannot change structure.

## 8. Salesforce integration (verified against installed CLI help; not yet exercised on a live org)
- **OAuth**: authorization-code + PKCE (S256), `state` bound to user/org/connection draft, exact redirect URI allow-list, minimal scopes
  (`api refresh_token`), host selection by declared env (`test.` vs `login.`), identity + environment verification after exchange
  (`/services/oauth2/userinfo`, then SOQL `SELECT Id, IsSandbox, OrganizationType FROM Organization`). The **org-derived** type wins; a mismatch
  with the declared type aborts the connection.
- **REST/Tooling discovery** (read-only, allow-listed, bounded, backoff on 429/5xx).
- **CLI runner** (`SfCliRunner`): allow-listed operations → argv arrays (no shell); per-job temp workspace + `SF_DATA_DIR`/`SFDX_...` isolation;
  non-interactive `--json`; sanitized env; timeouts & output caps; auth through `sf org login access-token --instance-url … --no-prompt` with the token
  passed only via `SF_ACCESS_TOKEN` in the child env; workspace + auth context destroyed in `finally`; raw logs stored encrypted/restricted, normalized
  result objects returned. Verified commands: `agent validate authoring-bundle`, `agent publish authoring-bundle`, `agent test create|run|results`,
  `project deploy validate|quick|start|report`.
- **API-version adapters**: v68+ model (`AiAuthoringBundle`, `AiAgentDefinition`, `AiAgentDefinitionVersion`) implemented; ≤v67 legacy model is
  *detected and refused* with an actionable error (never mixed).

## 9. Deployment & approval binding (ADR-0008, ADR-0002)
State machine: `draft → pending_approval → approved → deploying → succeeded | failed`; `pending_approval → rejected`; approval revocation moves
`approved → draft`-equivalent via a **new** deployment (records are never edited). Tables: `deployments` (request), `approvals` (immutable
decisions), `approval_revocations` (append-only), `deployment_attempts` (executions), `deployment_components` (per-component results).
**Binding tuple** stored on the approval: `(deployment_id, sf_org_id, connection_id, package_checksum, package_id, validation_job_id?, approver_id,
approver_role)`. **Worker pre-flight (all must pass; any failure → attempt `blocked`, deployment `failed`, audit event):**
1. approval row exists, decision=approved, not revoked, belongs to this deployment;
2. `sha256(stored package)` recomputed == approval checksum == deployment checksum (package immutable);
3. connection still `connected`, `sf_org_id` == approval org id, **live identity call** returns the same org id, org type unchanged;
4. approver still an active member with `deployments.approve`, and ≠ requester unless (non-production **and** tenant policy allows);
5. requester still authorized; project state valid; no newer approval invalidation;
6. production only: tenant policy still on, connection deploy-enabled, check-only validation job succeeded for this checksum + org and is within freshness window,
   agent tests passed for the checksum in a non-production org;
7. granted OAuth scopes ⊆ required scopes; remote deploy job not already running for this deployment (idempotency).

## 10. Frontend (ADR-0013)
Next.js (App Router) + TypeScript strict + Tailwind; TanStack Query; API client generated from `openapi.json`; OIDC via `oidc-client-ts`
(PKCE) with a local dev-login when `NEXT_PUBLIC_DEV_AUTH=true`. Eight screens (Doc 2 §3) + settings/members/audit. Design principles:
evidence-first review screens, explicit environment badges (Sandbox / Dev Edition / **Production** in warning colour), stepper for the project
pipeline, job progress with polling, destructive/approve actions behind confirmation dialogs that restate org + checksum.

## 11. Observability & operations
Structured JSON logs (request_id, organization_id, project_id, job_id, deployment_id), redaction filter, `/health/live`, `/health/ready`
(DB, storage, key provider), OpenTelemetry hooks (optional dependency, off by default), metrics for job latency/failures/AI token cost
(no prompts logged). Alerts recommended on: repeated auth failures, cross-tenant denials, approval-bypass attempts, worker pre-flight blocks.

## 12. Data retention
Audit events append-only (DB trigger blocks UPDATE/DELETE for app roles). Packages/logs in object storage keyed by tenant prefix; disconnecting an
org revokes tokens, deletes token material and marks snapshots `disconnected` (purge job after retention window; default 90 days, configurable).

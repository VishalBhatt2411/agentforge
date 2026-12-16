# AgentForge — Implementation Plan

Principle: finish each milestone with tests and a demonstrable state before starting the next. The critical path is proving the
**Salesforce lifecycle** (M0), not the UI. Status is tracked in `docs/PROGRESS.md`; requirement mapping in `docs/TRACEABILITY.md`.

## Milestones
Status (2026-12-16): M0–M9 done (against fakes; see PROGRESS.md), M10 not started.

| # | Milestone | Deliverables | Exit gate |
|---|---|---|---|
| **M0** | Foundation & contract | Monorepo, git, CLAUDE.md, ADRs, settings, DB roles, migrations, RLS, error model, logging, health, CI scripts | Tenant-isolation tests pass as non-privileged role; `check` script green |
| **M1** | Identity & tenancy | OIDC/dev auth, users, orgs, memberships, invitations, six-role matrix, tenant policy, audit framework | Role matrix + cross-tenant negative tests pass |
| **M2** | Clients & Salesforce connections | Clients CRUD, OAuth PKCE, envelope-encrypted tokens, identity + environment verification, connection test/disconnect/flags | Fake-Salesforce integration tests pass; tokens never in responses/logs (test) |
| **M3** | Job system & discovery | Postgres queue, worker, job API, allow-listed discovery, inventory snapshots with provenance | Discovery job runs end-to-end against fake org; retry/idempotency tests |
| **M4** | Projects, requirements, AI analysis | Projects state machine, versioned requirements, provider port, Stage 1 + eval fixtures (incl. injection) | Schema-valid output; ambiguity list; injection fixtures pass |
| **M5** | Blueprint design | Stage 2 rule engine, spec versioning, edit/approve immutability, verified-vs-assumed metadata | Approved spec is read-only (DB + API test) |
| **M6** | Templates & generation | Template registry/sync, sandboxed renderer, sales-productivity templates, deterministic package + checksum, download | Same input ⇒ byte-identical package + checksum (test) |
| **M7** | Validation & testing | Static validators, CLI runner (allow-list, isolation, redaction), test-case generation, test-run orchestration | Validators catch seeded defects; CLI argv/redaction tests; unverified-template gate |
| **M8** | Deployments & approvals | Preview, request, approval/rejection/revocation, checksum+org binding, worker pre-flight, production safeguards, attempts/components/logs | Full binding test-matrix (stale/mismatched/revoked/self-approval/prod-policy) passes |
| **M9** | Reports, dashboard, UX | Report generation, dashboard aggregates, the eight screens + settings/members/audit | E2E scripted journey (fake Salesforce + offline AI) passes |
| **M10** | Hardening & live-org proving | Security review, perf pass, runbooks, **first live-org run** (verify templates; flip to `cli_verified`), OTel | Documented live validation on ≥2 eligible orgs |

## Work breakdown conventions
- Each milestone: spec refs → design notes (ADR if architectural) → migration → domain → repository/service/router → tests → docs/progress.
- Definition of done (every feature): acceptance criteria written; API/schema + authz implemented; unit + integration + **negative
  authorization / tenant tests**; errors normalized; no secrets in logs; docs/examples updated; `scripts/check.ps1` green.

## Risks & mitigations (condensed from Doc 1 §18 + new)
| Risk | Mitigation |
|---|---|
| Agent Script / bundle syntax unverified | Verification gate (ADR-0010); M10 live proving; templates versioned per API version |
| Production blast radius (owner override) | ADR-0002 safeguards; default-off policies; validate→quick deploy; no activation |
| API-version fragmentation | Adapter families; refuse v≤67 with guidance |
| LLM invalid/unsafe design | Schemas, rule engine, human review, tests, eval fixtures |
| Customer metadata sensitivity | Metadata only, minimisation, redaction, tenant isolation, encryption |
| CLI execution risk | Allow-list argv builder, isolated workspace/auth, env sanitisation, timeouts |
| Agent tests mutate data | Never run in production; warning + dedicated test data guidance |
| Template maintenance | Registry, compatibility tests, deprecation status |
| OneDrive-synced working tree | venv outside repo; `node_modules` guidance in CLAUDE.md |

## Out of this plan (future releases)
Agent activation, runtime monitoring/optimisation, marketplace/billing, SSO/SCIM, additional agent families
(`template-library/` has placeholders), Celery/SQS queue adapter, AWS KMS adapter implementation (port + local provider ship now).

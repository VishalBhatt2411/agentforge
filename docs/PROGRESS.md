# AgentForge — Progress & Decision Log (living document)

> Update at the end of every working session. This is the memory of the project. Keep it honest: record what was *verified*,
> what was only *written*, and what is *unknown*.

## Current status
- **Date:** 2026-12-16 · **Milestones done:** M0, M1 (tenancy/RLS/auth/audit/jobs API), M2 (clients + Salesforce connections), M3 (worker + discovery). **Next:** M4 (projects, requirements, AI Stage 1).
- Backend: 150 tests passing (91% coverage), `ruff` and `mypy --strict` clean. Frontend not started.
- Salesforce integration is exercised only against an in-repo fake (`tests/fakes/salesforce.py`); nothing has touched a live org.

## Original objectives (do not lose)
1. Professional-grade Agentforce implementation platform for Salesforce partners (Doc 1 + Doc 2).
2. Owner overrides: Sandbox + Developer Edition + **Production** support; six roles (Doc 2); approval binding strictly per Doc 1.
3. Architect owns all other decisions; robust, scalable, secure, production-ready; polished UX.
4. Never drift: CLAUDE.md §2 rules are binding; ADRs record every architectural decision.

## Environment facts (authoring machine, 2026-12-16)
Windows 11, git 2.56, Node 26.13, Python 3.14.10, uv present, PostgreSQL 16 server present (not used; a private throw-away cluster is used for
tests), **no Docker, no Redis**, Salesforce CLI 2.152.14 installed (no org authenticated). Salesforce docs host returned HTTP 403 to automated
fetches → Agent Script syntax **unverified** (ADR-0010).

## Decision log (chronological, links to ADRs)
| Date | Decision | ADR |
|---|---|---|
| 2026-12-16 | Reconcile docs; precedence order; owner overrides binding | 0001 |
| 2026-12-16 | Environment classification derived from org; production safeguards | 0002 |
| 2026-12-16 | Postgres job queue instead of Celery/Redis | 0003 |
| 2026-12-16 | OIDC + locked dev auth; envelope encryption; RLS roles design | 0004–0006 |
| 2026-12-16 | Canonical spec + adapters; approval binding; AI provider port; template verification gate | 0007–0010 |
| 2026-12-16 | Sync SQLAlchemy; OAuth callback via web app; frontend stack | 0011–0013 |
| 2026-12-16 | Production connection `deploy_enabled` flag is OWNER-only (POLICY_MANAGE) and requires tenant policy on (ADR-0002 text corrected) | 0002 |
| 2026-12-16 | Discovery runs long network I/O outside DB transactions; refreshed tokens persisted in a short follow-up txn | 0003 |
| 2026-12-16 | Jobs that cannot be safely re-run (deploy/validate/test) are failed `LOST_WORKER` + `needs_reconciliation`, never auto-requeued | 0003, 0008 |

## Milestone checklist
(☐ not started · ◐ partial · ☑ done & verified). Details of each in IMPLEMENTATION_PLAN.md.
- M0 ☑ · M1 ☑ · M2 ☑ (against fake SF) · M3 ☑ · M4 ☐ · M5 ☐ · M6 ☐ · M7 ☐ · M8 ☐ · M9 ☐ · M10 ☐

## Verified vs unverified
| Item | State |
|---|---|
| sf CLI commands & flags listed in ARCHITECTURE §8 | **Verified** against installed `--help` |
| Salesforce OAuth / REST / Tooling / CLI flows on a live org | **Unverified** (no org available) |
| Agent Script syntax, `.bundle-meta.xml`, Flow XML, test-spec YAML in templates | **Unverified** → gated (ADR-0010) |
| Docker compose stack | **Unverified** (Docker unavailable) |
| Agentforce readiness heuristic (Tooling sObject names such as `AiAuthoringBundle`) | **Unverified** guess — confirm on a live org (M10) |
| Org-type classification (`IsSandbox` / `OrganizationType`) | Implemented per documented fields; **unverified** on live orgs |

## Open questions for the product owner
1. IdP choice (Keycloak/Entra/Okta/Auth0) and hosting/KMS provider.
2. Who registers the Salesforce External Client App / Connected App and with which scopes (assumed `api refresh_token`).
3. Live AI provider/model + data-processing terms (default: Anthropic via `LLM_PROVIDER=anthropic`).
4. A dedicated Agentforce-enabled sandbox + Developer Edition org for M10 live proving.
5. Default production validation freshness window (set to 72h) and whether two-person approval (two distinct approvers) is wanted for production.

## Next actions
See the top unchecked items in the current milestone of IMPLEMENTATION_PLAN.md.

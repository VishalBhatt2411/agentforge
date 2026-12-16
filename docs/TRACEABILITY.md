# Requirements Traceability (Doc 1 FR-001 … FR-040)

Status: ☐ planned · ◐ in progress · ☑ implemented+tested. Updated each milestone (see PROGRESS.md).

| FR | Feature | Milestone | Module / location | Status |
|---|---|---|---|---|
| FR-001 | Tenant management | M1 | modules/tenancy | ☑ |
| FR-002 | Membership & invitations | M1 | modules/tenancy | ☑ |
| FR-003 | Server-side authorization | M1 | core/security, domain/permissions | ☑ |
| FR-004 | Client management | M2 | modules/clients | ☑ |
| FR-005 | Salesforce OAuth (PKCE, state) | M2 | modules/salesforce, integrations/salesforce/oauth | ☑ |
| FR-006 | Credential protection | M2 | core/crypto, modules/salesforce/vault | ☑ |
| FR-007 | Connection verification | M2 | modules/salesforce/service | ☑ |
| FR-008 | Org discovery (allow-list, snapshot) | M3 | integrations/salesforce/discovery | ☑ |
| FR-009 | Discovery provenance | M3 | modules/salesforce (snapshot items) | ☑ |
| FR-010 | Project management | M4 | modules/projects | ☑ |
| FR-011 | Requirement capture/versioning | M4 | modules/projects | ☑ |
| FR-012 | Requirement analysis (schema JSON) | M4 | modules/design, integrations/ai | ☑ |
| FR-013 | Missing/ambiguous flagged | M4 | modules/design | ☑ |
| FR-014 | Architecture generation | M5 | modules/design/rules | ☑ |
| FR-015 | Org-aware design, verified vs assumed | M5 | modules/design/rules | ☑ |
| FR-016 | Blueprint editing/versioning | M5 | modules/design | ☑ |
| FR-017 | Blueprint approval (immutable) | M5 | modules/design + DB trigger | ☑ |
| FR-018 | Template registry | M6 | templates/registry | ☑ |
| FR-019 | Compatible template selection | M6 | templates/planner | ☑ |
| FR-020 | Deterministic artifact generation | M6 | templates/render, modules/generation | ☑ |
| FR-021 | Artifact provenance | M6 | modules/generation | ☑ |
| FR-022 | Artifact preview/download | M6 | modules/generation | ☑ |
| FR-023 | Static validation | M7 | modules/validation | ☑ |
| FR-024 | Salesforce CLI validation | M7 | integrations/salesforce/cli | ☑ |
| FR-025 | Test generation | M7 | modules/testing | ☑ |
| FR-026 | Test execution | M7 | modules/testing + CLI | ☑ |
| FR-027 | Test-data safety warning | M7 | modules/testing | ◐ |
| FR-028 | Deployment preview | M8 | modules/deployments | ◐ |
| FR-029 | Deployment request (immutable package) | M8 | modules/deployments | ☑ |
| FR-030 | Approval gate (checksum + org bound) | M8 | domain/approval, modules/deployments | ☑ |
| FR-031 | Separation of duties | M8 | domain/approval | ☑ |
| FR-032 | Worker-only execution | M8 | worker/handlers/deploy | ☑ |
| FR-033 | Idempotency | M3/M8 | modules/jobs, deployments | ☑ |
| FR-034 | Deployment logging | M8 | modules/deployments | ◐ |
| FR-035 | Audit trail | M1→ | modules/audit | ☑ |
| FR-036 | Documentation/handover reports | M9 | modules/reports | ☐ |
| FR-037 | Dashboard | M9 | modules/dashboard | ◐ |
| FR-038 | Template administration | M6 (CLI) / later UI | templates/admin | ◐ |
| FR-039 | Notifications | M9 (in-app) | modules/notifications | ☐ |
| FR-040 | Monitoring (P2) | future | — | — |

Notes (updated 2026-12-16):
- ☑ for anything Salesforce-facing means *implemented and tested against the in-repo fakes* (Salesforce REST/OAuth fake, `FakeCli`);
  none of it has run against a live org (milestone M10). See PROGRESS.md "Verified vs unverified".
- FR-027 ◐ safety wording is embedded in generated test expectations (confirmation-before-mutation cases); a UI warning is part of the web app.
- FR-028 ◐ the deployment detail view (binding, blockers, package files, validation/test evidence) is the preview; no file-level diff against the org.
- FR-034 ◐ attempts, pre-flight records, components and redacted result tails are stored; full raw CLI logs are not persisted.
- FR-036 ☐ handover/documentation report generation is not built. FR-039 ☐ notifications are not built (in-app job indicator only).
- FR-037 ◐ dashboard API done (`GET /dashboard`); UI status in PROGRESS.md. FR-038 ◐ template registry sync is a script/CLI; no admin UI.

Owner overrides: environments (ADR-0002) → M2/M8; six roles → M1; Doc-1 approval binding (ADR-0008) → M8.

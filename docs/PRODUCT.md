# AgentForge — Product Definition (reconciled)

This document consolidates Doc 1 (Master Blueprint) and Doc 2 (Final MVP Blueprint) plus the product-owner overrides into one
product definition. Original wording is preserved in `docs/source/`. See ADR-0001 for how conflicts were resolved.

## 1. Vision
From business requirement to a **reviewed, tested, approved Agentforce implementation package** — with far less repetitive
architecture, configuration, test-authoring and documentation effort. AgentForge **orchestrates** Salesforce's official tooling
(Salesforce CLI / Agentforce DX, Metadata/REST APIs); it does not replace Agentforce Builder, Setup or DevOps Center.

Principles: AI proposes · deterministic software validates · humans authorize · isolated workers execute · never invent metadata ·
prefer standard actions/Flow, Apex only when justified · templates are versioned and independently releasable · tenant isolation,
least privilege, auditability and safe failure are foundations · optimise one end-to-end use case before breadth.

## 2. Customers & personas
Primary buyer: Salesforce consulting companies / implementation partners / delivery teams.
Roles in the product (six, Doc 2): OWNER, ADMIN, ARCHITECT, DEVELOPER, QA, VIEWER (see CLAUDE.md §4). Doc 1's "Deployment Approver" is
realised as the *permission* `deployments.approve` held by OWNER and ADMIN; Doc 1's "Client Reviewer" is a VIEWER. Doc 2's
"Project Manager / Delivery Lead" is served by the dashboard (read access via VIEWER/ADMIN).

## 3. Scope
### In scope (v1)
| Area | Capability |
|---|---|
| Tenancy | Partner organizations, memberships, invitations, six roles, tenant policy, audit log |
| Clients & orgs | Client records; Salesforce connections via OAuth (auth-code + PKCE) to **Sandbox, Developer Edition and Production** orgs; org identity verification & environment classification derived from the org itself |
| Discovery | Metadata-only, allow-listed, bounded, snapshotted inventory (objects/fields, Flows, invocable Apex, permission sets, Agentforce readiness) with provenance |
| Requirements | Versioned requirement capture (text + document upload) |
| AI analysis | Stage 1 requirement extraction → schema-valid JSON, with explicit ambiguities / unresolved questions |
| Architecture | Stage 2 org-aware blueprint using a deterministic rule engine; verified vs assumed metadata distinguished; architect edits & approves immutable versions |
| Generation | Stage 3/4 template planning + deterministic rendering of a Salesforce DX package (Agent Script authoring bundle, permission set, Flow, test spec, manifest) with provenance and checksums; limited allow-listed Apex |
| Validation | Static (schema, layout, references, policy) + Salesforce CLI validation (`agent validate`, `project deploy validate`) |
| Testing | Generated positive/negative/boundary/permission/injection/multi-turn tests; execution via `sf agent test` in eligible non-production orgs; results retained |
| Deployment | Preview → request → approval (checksum+org bound) → isolated worker execution → logs/components/results. Sandbox/Dev Edition: direct deploy. Production: validate → approve → quick-deploy |
| Reports | Solution design, agent inventory, test report, deployment report, handover (Markdown/HTML export) |
| Dashboard | Projects, orgs, agents, pending approvals, success rate, recent activity |

### Explicitly out of scope (v1)
Agent **activation** (automatic or otherwise), runtime monitoring/optimisation, template marketplace, partner billing, SSO/SCIM,
universal agent-type coverage, auto-remediation of every metadata conflict, replacing Salesforce tooling.

## 4. Reference use case (acceptance anchor) — Sales Productivity Agent
Internal sales user asks the agent to summarise an Opportunity (+ related Account context) and to create a follow-up Task **only
after explicit confirmation** (subject, due date, related record, owner shown first). Respects sharing/CRUD/FLS. Never invents
values. Out of scope for the agent: changing stage, sending external comms, mass updates.

## 5. End-to-end journeys
1. **Onboarding:** create org (tenant) → invite members/roles → create client → connect org (OAuth) → verify identity → discover.
2. **Requirement → blueprint:** capture → analyse (job) → blueprint (job) → architect edits → approve (immutable v-n).
3. **Blueprint → package:** select verified template set + API version → render → static validation → CLI validation → tests → package (immutable, checksummed).
4. **Package → org:** preview → deployment request → (production: check-only validate on target) → approval by a *different* OWNER/ADMIN → worker re-verifies → deploy → results/logs → handover report.

## 6. Environment matrix (owner override)
| Org type | Detected by | Connect | Test execution | Deploy |
|---|---|---|---|---|
| Sandbox | `Organization.IsSandbox = true` | login via `test.salesforce.com` | ✔ | ✔ (approval) |
| Developer Edition | `OrganizationType = 'Developer Edition'` | `login.salesforce.com` | ✔ | ✔ (approval) |
| Production | not sandbox, not Developer Edition | `login.salesforce.com` | ✘ (tests can mutate data) | ✔ only with production safeguards (ADR-0002) |

## 7. Success measures (hypotheses — baseline with design partners)
Requirement→blueprint median < 15 min (excl. review) · reproducible package from approved spec · all artifacts pass applicable
validation before deployment is enabled · no deployment without valid approval · every artifact traceable (requirement, spec,
template, generation run) · automated proof of cross-tenant denial.

## 8. Quality attributes
Security (tenant isolation, encryption, least privilege, injection resistance) · reliability (idempotent jobs, durable state,
safe failure) · observability (request/job/deployment correlation IDs, OpenTelemetry-ready) · performance (paged lists, bounded
discovery, async everything long) · maintainability (clean layering, typed contracts, versioned templates & prompts) ·
accessibility (WCAG AA) · professional UX (clear states, evidence-first review screens, no dead ends).

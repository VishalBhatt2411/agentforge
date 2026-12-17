# AgentForge — Progress & Decision Log (living document)

> Update at the end of every working session. This is the memory of the project. Keep it honest: record what was *verified*,
> what was only *written*, and what is *unknown*.

## Current status
- **Date:** 2026-12-16 · **Milestones:** M0–M8 done (backend complete, tested against fakes); M9 backend (dashboard + OpenAPI export) done; **web app built (see "Web app")**; M10 (live-org proving, hardening) **not started**.
- Backend: **295 tests passing** (one transient 500 in `test_packages_are_tenant_isolated` appeared once during a 31-minute, heavily contended full run and did not reproduce in isolation or in the module run — watch for flakiness), 93% coverage overall (≥ 85% on `domain/` + `modules/`), `ruff` + `ruff format` + `mypy --strict` clean (102 files).
- Salesforce integration (REST, OAuth, CLI) is exercised **only against in-repo fakes** (`tests/fakes/salesforce.py`, `tests/fakes/cli.py`); nothing has touched a live org.
- Local data: the private dev Postgres (port 5544) also holds a seeded `agentforge` dev database with the "Demo Partners" tenant (`scripts/seed.ps1 -Demo`).

## Original objectives (do not lose)
1. Professional-grade Agentforce implementation platform for Salesforce partners (Doc 1 + Doc 2).
2. Owner overrides: Sandbox + Developer Edition + **Production** support; six roles (Doc 2); approval binding strictly per Doc 1.
3. Architect owns all other decisions; robust, scalable, secure, production-ready; polished UX.
4. Never drift: CLAUDE.md §2 rules are binding; ADRs record every architectural decision.

## Environment facts (authoring machine, 2026-12-16)
Windows 11, git 2.56, Node 26.13, Python 3.14.10, uv present, PostgreSQL 16 server present (a private throw-away cluster on :5544 is used for
dev and tests), **no Docker, no Redis**, Salesforce CLI 2.152.14 installed (no org authenticated). Salesforce docs host returned HTTP 403 to
automated fetches → Agent Script syntax **unverified** (ADR-0010/0014).

## What exists (backend)
| Area | Where | Notes |
|---|---|---|
| Tenancy, six roles, policy, invitations, audit | `modules/tenancy`, `modules/audit`, `domain/permissions.py` | forced RLS + app authz; negative tests per role |
| Salesforce connections (OAuth PKCE, vault, verification, discovery) | `modules/salesforce`, `integrations/salesforce` | env type derived from the org itself; declared≠actual aborts |
| Projects, requirements (txt/md/docx), AI analysis, spec design/rules/approval | `modules/projects`, `modules/design`, `integrations/ai`, `domain/rules.py` | LLM output schema-validated; heuristic offline provider |
| Templates + deterministic generation + packages | `templates/`, `modules/generation`, `template-library/` | same input ⇒ byte-identical package/checksum; immutable in DB |
| Validation (static + CLI) and tests (generate + run) | `modules/validation`, `modules/testing`, `integrations/salesforce/cli.py` | tamper check before org contact; tests never in production (API + worker + DB CHECK) |
| Deployments, approvals, worker pre-flight, reconcile | `modules/deployments`, `worker/handlers/deployment.py` | ADR-0008/0016; production gates, crash safety, DB guards, tenant isolation tested |
| Dashboard | `modules/reports` | role-aware roll-ups |
| Ops | `scripts/*.ps1`, `apps/api/scripts/*.py`, `Dockerfile`, `infra/docker-compose.yml`, `.github/workflows/ci.yml` | Docker/CI **unverified** |

## Decision log (chronological, links to ADRs)
| Date | Decision | ADR |
|---|---|---|
| 2026-12-16 | Reconcile docs; precedence order; owner overrides binding | 0001 |
| 2026-12-16 | Environment classification derived from org; production safeguards | 0002 |
| 2026-12-16 | Postgres job queue instead of Celery/Redis | 0003 |
| 2026-12-16 | OIDC + locked dev auth; envelope encryption; RLS roles design | 0004–0006 |
| 2026-12-16 | Canonical spec + adapters; approval binding; AI provider port; template verification gate | 0007–0010 |
| 2026-12-16 | Sync SQLAlchemy; OAuth callback via web app; frontend stack | 0011–0013 |
| 2026-12-16 | Production connection `deploy_enabled` is OWNER-only (POLICY_MANAGE) and requires tenant policy on | 0002 |
| 2026-12-16 | Discovery runs long network I/O outside DB transactions; refreshed tokens persisted in a short follow-up txn | 0003 |
| 2026-12-16 | Jobs that cannot be safely re-run (deploy/validate/test) are failed `LOST_WORKER` + `needs_reconciliation`, never auto-requeued | 0003, 0008 |
| 2026-12-16 | Template versions immutable; "verified" is package-checksum evidence (passed `cli_agent_validate`), not a mutable template flag | 0014 |
| 2026-12-16 | CLI: single allow-listed argv builder, isolated per-job HOME workspace, token only via env, tamper + live-identity checks before any CLI call | 0015 |
| 2026-12-16 | Deploy: two-pass pre-flight, invalidating vs recoverable violations, `--async` start with persisted remote id, never auto-retry, reconcile by asking Salesforce, reaper→reconcile | 0016 |
| 2026-12-16 | Web calls the API only through a server-side proxy (httpOnly cookie token; no token in browser JS) | web README |

## Milestone checklist
(☐ not started · ◐ partial · ☑ done & verified against fakes). Details in IMPLEMENTATION_PLAN.md.
- M0 ☑ · M1 ☑ · M2 ☑ · M3 ☑ · M4 ☑ · M5 ☑ · M6 ☑ · M7 ☑ · M8 ☑ · M9 ☑ (backend + web; web not run against a live IdP/org) · M10 ☐

## Web app
`apps/web` (Next.js 15, React, TypeScript strict, Tailwind, TanStack Query, generated OpenAPI types). Browser → Next BFF proxy → API:
the bearer token lives in an httpOnly cookie, the browser never sees it; proxy has header allow-lists, origin/CSRF checks, path validation.
Screens: shell + org switcher, dashboard, clients + connections (connect/discover/inventory/deploy flag), projects workspace
(requirements, spec editor, package viewer/ZIP, validation, tests, deployments), **deployment approval screen** (binding card with full
checksum, blockers and production-safeguard checklists, approve/reject/revoke/execute/reconcile dialogs restating checksum + org + environment,
typed org-name confirmation for production), approvals inbox, deployments list, jobs, audit log, settings (members, invitations,
tenant policy with typed confirmation, role matrix).
- **Verified:** `eslint --max-warnings=0`, `tsc --noEmit`, 136 Vitest tests (incl. role-matrix parity with `domain/permissions.py`), `next build` — re-run independently by the lead. The API was also smoke-tested live (health, `/auth/me`, `/dashboard`) against the seeded dev database with a dev token.
- **Not verified:** only the main golden path was driven in a browser (see "Browser UI pass"); OIDC login/callback (unit-tested helpers only; needs a real IdP); accessibility: see "Accessibility pass" below.
- **Known gaps:** no list-jobs endpoint (Jobs page tracks jobs started from this browser + lookup by id); CSP still allows `'unsafe-inline'` scripts in production (nonce CSP is a follow-up); `npm audit` shows 2 findings in Next's bundled PostCSS (fix needs next@16); `npm ci` replaces the `node_modules` junction with a real folder inside OneDrive — re-link it (see `apps/web/README.md`).

## Security review (independent read-only review, 2026-12-16)
Approval binding, tenant isolation, secret handling, CLI argv/path handling, JWT/OAuth were reviewed and found sound (no double-execution
path, no cross-tenant path, no token in logs/argv/payloads). Findings and disposition:
| # | Sev | Finding | Disposition |
|---|---|---|---|
| 1 | High | Invitation takeover via unverified / `preferred_username` email | **Fixed**: tokens without `email_verified=true` are rejected, no `preferred_username` fallback, `af_accept_invitations` now uses the stored email (migration 0003) |
| 2 | Med | Pre-flight facts stale between first read and attempt start | **Fixed**: `_begin_attempt` re-reads policy/connection/roles/evidence under the deployment row lock (FOR SHARE on org + connection) and re-judges |
| 3 | Med | Timeout/garbled `deploy start` finalised as plain failure | **Partly fixed**: reported as `DEPLOY_STATE_UNKNOWN` with an explicit "check the org's Deployment Status" message and `remote_state_unknown` in the result. **Open:** no automatic remote lookup (needs a verified listing command, M10) and no hard block on re-requesting |
| 4 | Med | Quadratic regex DoS in .docx parsing; route blocked the event loop | **Fixed**: linear bounded tag scanner; upload route is a sync handler (threadpool) |
| 5 | Low | `validation.cli` jobs requeueable after crash | **Fixed** (`NON_REQUEUEABLE`) |
| 6 | Low | Idempotency keys shared a namespace with system keys/endpoints | **Fixed**: client keys are hashed per (method, path) into a `c:` namespace |
| 7 | Low | Job cancel race | **Fixed**: atomic conditional UPDATE |
| 8 | Low | Local key provider silently accepted in staging/production | **Fixed**: requires explicit `ALLOW_LOCAL_KEY_PROVIDER=true`; KMS adapter still to be written |
| 9 | Low | `deploy_enabled` only gates production | **Accepted/documented** (ADR-0002 scopes it to production); UI wording to match |
| 10 | Low | Evidence ids not DB-pinned after submit | **Fixed** (trigger in migration 0003). Comparing `approval.package_id`/`validation_run_id` in the worker pre-flight is still open (DB trigger already covers `package_id`) |
| 11 | Low | CLI validators used `match` (`$` accepts trailing newline) | **Fixed** (`fullmatch`) |
Not covered by the review: RLS grants against a live cluster (covered by the test suite), template-library integrity, prompt path beyond reading.
Windows note: `subprocess.run(timeout)` kills only the direct child; a wrapper-spawned `node` may outlive a timed-out `sf` call (M10: process-tree kill).

## Browser UI pass (2026-12-16)
Driven by hand in the in-app browser against a real API + worker + `next dev` on the seeded dev database (dev login, six demo roles).
Walked: login, org bootstrap, dashboard, clients, connect-org dialog, projects, requirements → analysis (worker job) → spec generate/approve →
package generate (checksum, unverified-template banner, ZIP download) → static + CLI validation → deployment request (gate refusal shown) →
submit → Admin approval dialog (full binding restated) → execute → worker pre-flight **blocked** with the approval kept → audit log; Viewer role gating.
**Defects found and fixed:**
| # | Defect | Fix |
|---|---|---|
| 1 | Every tenant call on first visit failed `ORG_HEADER_MISSING` (active org only defaulted in React state, never in the store the API client reads); in-memory fallback was never read | Session provider syncs the store before rendering children; `getActiveOrgId` reads the fallback |
| 2 | Requirement analysis rendered empty (UI read the envelope instead of `analysis.document`); edit dialog edited the envelope | `analysisDocument()` helper |
| 3 | **Offline analysis provider turned "must never delete records" into a *Delete records* capability** and missed inflected verbs (summarises, creates) | Negation-aware extraction (prohibitions become security restrictions) + inflection support; regression test |
| 4 | An approved spec still showed "Not approvable yet"; long finding paths overflowed the page | Badge reflects status; `break-all` |
**Environment finding (fixed):** on Windows a deep `STORAGE_LOCAL_ROOT` pushed package paths over MAX_PATH (260) and generation crash-looped with `WinError 206`. The local store now routes all file I/O through `io_path()` (extended-length `\\?\` form on Windows, no-op elsewhere), so storage works at any depth without the OS long-path setting; regression test `tests/unit/test_local_storage.py` (fails without the fix). Not covered: the Salesforce CLI's own per-job workspace under the temp dir.
**Method caveats (not product behaviour):** the Salesforce org was a **clearly labelled fake connection row** inserted into the local dev DB, and the passing CLI validation evidence that let a deployment be requested was **fabricated in that dev DB** purely to view the approval screens (the product correctly refused the request without it: `TEMPLATES_UNVERIFIED`). No Salesforce contact was possible or made. The OIDC login path, real OAuth, discovery, real CLI validation/deploy and test runs were **not** exercised.
**Not yet exercised in the UI:** tests tab, production flows (typed org-name confirmation), reject/revoke dialogs, members/invitations, tenant policy toggle, (keyboard pass: see "Accessibility pass"; phone layout: see "Mobile layout pass").
UX polish (done after the pass, verified in the browser): finished jobs now refresh the project record so the header status and "Next:" hint never go stale; the landing tab is chosen once (a status change no longer yanks the user to another tab); the "Next:" hint names the role that can act when the viewer cannot (e.g. an Owner sees "Next, for an Architect…"); Package empty state matches the spec state; stepper and dense spec-editor rows stack at narrow widths; tab strip no longer shows a stray scrollbar; friendly hints for `UPSTREAM_UNAVAILABLE` / `SERVER_ERROR`.
Operational note: the "server error" seen in the browser after the pass was not a product bug — stopping the dev task left an orphaned `next` server process whose workers had died, so it answered HTTP 500 (HTML). With a healthy web server and the API down the UI shows "The AgentForge API is unreachable" (502). When stopping the dev server, kill the whole process tree.

## Accessibility pass (2026-12-17)
Method: full `jsx-a11y` recommended lint rules; **axe-core** (WCAG 2.0/2.1/2.2 A+AA + best-practice) run in the browser in **light and dark** on dashboard, clients (+detail, connect dialog), projects, all six project tabs, deployments (+detail, revoke dialog), approvals, audit, jobs, settings (all tabs), mobile-nav and jobs drawers; real key presses for skip link, tab order, menus (Enter/Space/Arrows/Esc), dialogs (focus in, trap, Esc, focus return), tabs (Arrow/End), form validation.
| Found | Fix |
|---|---|
| Dark accent/danger text and white-on-accent buttons below 4.5:1; `--faint` 4.36:1 on subtle | Split fill vs text tokens (`--accent-fg`, `--danger-fg`), darker dark-mode fills, `--faint` darkened; production banner fill fixed |
| Controlled dialogs lost focus on close (landed on `<body>`) and opened on the close button | `Dialog` remembers the opener and restores focus (falls back to `<main>`); initial focus = first field, else Cancel/first footer button |
| Visible label not in accessible name (Jobs button, account menu); `aria-label` on plain spans (role chip, nav badge) | Content-based names with `sr-only` text |
| Horizontally/vertically scrolling tables, code and logs unreachable by keyboard | `ScrollRegion` (focusable, labelled region) used by `Table` and every scrollable `pre` |
| Invalid nested `<dl>` in the approval/binding summary dialog | Split into two valid lists |
| Heading levels skipped (empty states, spec revisions, policy cards) | `EmptyState` defaults to h2; headings corrected |
| Menu highlight was a faint background only | 2px ring on highlighted menu items |
| Toasts (incl. error with request id) vanished after a fixed time | Auto-dismiss pauses on hover/focus |
| Repeated "Inputs / Remove input 1 / Add input" in spec editor indistinguishable | Group + button names carry "of action N / component N" |
| Generic tab titles; some `<main>` not focus targets for the skip link; no sign-in progress announcement | `useDocumentTitle` on project/client/deployment; `tabIndex=-1` on every `main`; sr-only "Signing in…" |
Guard rails added: `jsx-a11y` recommended rules in `eslint.config.mjs`; `src/test/a11y.ts` (axe in Vitest) + 16 new tests (dialog focus/trap/restore, scroll regions, toast timing, DecisionDialog and SpecEditor axe + naming; the DecisionDialog axe test fails on the old markup).
**Not done / not verified:** no real screen reader (NVDA/JAWS/VoiceOver) was run — checks are axe + the accessibility tree + keyboard behaviour; colour contrast was only measured on rendered states (e.g. the production banner appears only when production deploys are enabled); Windows forced-colors mode, 200%/400% zoom reflow and touch target sizes were not tested; disabled switches (non-Owner policy view) are not focusable (state is shown by an adjacent badge).

## Mobile layout pass (2026-12-17)
Method: browser pane emulating a phone (375x812, touch UA) with a script that lists every element past the viewport edge outside a real scroller, plus interactive targets under 24px; run on dashboard, clients (+detail, Connect dialog, New client dialog), projects, all six project tabs, deployments (+detail, Revoke dialog), approvals, audit, jobs, settings, mobile-nav and jobs drawers, theme/org menus. Final state: no horizontal page overflow on any of them.

Defects found and fixed:
- Header overflowed (hamburger/theme/account buttons squeezed or pushed off screen): tighter gaps, `shrink-0` on icon buttons, org switcher truncates.
- Document was 454px wide because `sr-only` text (the copy button's live region) is absolutely positioned and its containing block was the page: `ScrollRegion` is now `relative`.
- Long request id in error panels pushed the chip off screen: it now wraps (`break-all`).
- Wide tables forced sideways scrolling for non-essential columns: secondary columns (notes, target org, API, updated, requester, package, created, joined, expires, audit target) are hidden below `sm`; the data stays reachable on the detail pages.
- Deployment timeline was five stacked cards: two columns on phones.
- Dashboard KPI cards: two columns on phones.
- Form controls were 14px, which makes iOS Safari zoom the page on focus: 16px below `sm`.
- Tap targets: links in table cells, breadcrumbs, detail rows and the jobs drawer, and the copy button, now at least 24px (WCAG 2.2 AA 2.5.8). Native checkboxes keep their label as the target.
- Dialogs use `90dvh` so they fit above mobile browser chrome.
Tests: `components/__tests__/mobile.test.tsx` pins the class contracts (jsdom has no layout). Web suite 161 tests, lint/tsc/build clean.
**Not done:** real devices (iOS Safari/Android Chrome), landscape and tablet widths, software-keyboard overlap in dialogs, the login page at phone width (a signed-in session redirects away from it), 44px targets (AAA).

## Verified vs unverified
| Item | State |
|---|---|
| sf CLI commands & flags (`agent validate authoring-bundle`, `agent test create/run/results`, `project deploy validate/quick/start/report`, `org login access-token`) | **Verified** against installed `--help` (2.152.14), incl. `--async` on start/quick and `--wait` on report |
| `SF_ACCESS_TOKEN` env var used by `org login access-token --no-prompt` | **Unverified** (from memory) — confirm in M10 |
| Test-spec YAML keys (`subjectType`, `subjectName`, `testCases[utterance, expectedTopic, expectedActions, expectedOutcome]`) and `agent test run --result-format json` output shape | **Unverified**; result parsing refuses to report PASS for unrecognised shapes |
| `deploy start/quick/report --json` result shapes (`result.id`, `status`, `details.componentSuccesses/Failures`, `numberComponentErrors`) | **Unverified** (documented shapes assumed); unknown statuses are treated as *pending*, never as success |
| Salesforce OAuth / REST / Tooling / CLI flows on a live org | **Unverified** (no org available) |
| Agent Script syntax, `.bundle-meta.xml`, Flow XML in templates | **Unverified** → gated (ADR-0010/0014) |
| Docker compose stack, Dockerfile, GitHub Actions workflow | **Unverified** (never run) |
| Agentforce readiness heuristic (Tooling sObject names such as `AiAuthoringBundle`) | **Unverified** guess — confirm on a live org (M10) |
| Anthropic provider (live call) | **Unverified**; the offline heuristic provider is what tests exercise |
| Org-type classification (`IsSandbox` / `OrganizationType`) | Implemented per documented fields; **unverified** on live orgs |

## Known gaps / follow-ups
- FR-036 (handover report generation) and FR-039 (notifications) are not built; FR-038 template admin is script-only (see TRACEABILITY.md).
- Raw CLI logs are not persisted (only redacted tails + parsed summaries); `log_key` columns are unused.
- Two-person approval for production (two distinct approvers) is not implemented — open question 5.
- Reconciler polls every 60 s for up to 120 polls, then declares the state unknown (does not guess).
- Local package storage only (a storage port exists; S3/KMS adapters are not written).
- Line endings: the repo normalises to LF (`.gitattributes`); Windows working copies show harmless CRLF warnings.

## Open questions for the product owner
1. IdP choice (Keycloak/Entra/Okta/Auth0) and hosting/KMS provider.
2. Who registers the Salesforce External Client App / Connected App and with which scopes (assumed `api refresh_token`).
3. Live AI provider/model + data-processing terms (default: Anthropic via `LLM_PROVIDER=anthropic`).
4. A dedicated Agentforce-enabled sandbox + Developer Edition org for M10 live proving.
5. Default production validation freshness window (set to 72h) and whether two-person approval is wanted for production.

## Next actions
1. Remaining security items: automatic remote lookup for `DEPLOY_STATE_UNKNOWN`, worker compare of approval package/validation ids, process-tree kill on Windows, KMS key provider.
2. M10: first live-org run — verify the unverified items above, then cut new template versions with `verification: cli_verified`.
3. Decide open questions 1–5.

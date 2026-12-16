# ADR-0016: Deployment execution, worker pre-flight and reconciliation

- **Status:** Accepted (implements ADR-0008; ADR-0002 production flow)
- **Date:** 2026-12-16

## Context
Owner override #3 / Doc 1 §7.2, §13.1: an approval is valid for exactly one deployment id, one target org id and one package
checksum; the worker re-verifies everything immediately before execution and stops safely on any mismatch. Deployments are not
idempotent and must not be retried blindly (CLAUDE.md §2).

## Decision
**Request → approval (API).** `deployments` rows are created `draft` bound to *(package id + checksum, connection id, sf org id, org
type)*; those columns are immutable (DB trigger). Submitting freezes the evidence binding (validation run, test run). The
`approvals` row stores the full binding tuple and is append-only; revocation is a separate append-only row. Every state change
takes a `SELECT … FOR UPDATE` on the deployment first, so approve/revoke/execute cannot interleave. Approver ≠ requester unless
the tenant allows self-approval — and **never for production**.

**Execution (worker), strictly ordered:**
1. Fresh read of every fact (deployment, approval + revocation, connection, org policy, current roles of requester and approver,
   bound evidence, active attempts) and a recomputed package checksum from storage.
2. **Pass 1 (no org contact):** `evaluate_preflight` without live facts. Any violation ⇒ blocked, Salesforce is never contacted.
3. **Pass 2:** prove live org id + environment type via the stored credentials, then re-judge with live facts.
4. Atomically: insert a `running` attempt (partial unique index = one active attempt) and move `approved → deploying`; the DB
   trigger re-checks that an approval bound to this deployment/org/checksum exists and is not revoked.
5. Non-production: `sf project deploy start --async`. Production: `sf project deploy quick --job-id <validated job> --async`
   (validate → approve → quick; the bound validation's job id is used). The **remote job id is persisted immediately**, then
   `deploy report --wait` settles it.

**Violation classes.** *Invalidating* (what was approved is not what would run: checksum/target/org changed, tampered package,
live org mismatch, approver no longer authorized, revoked, self-approval…) ⇒ attempt `blocked` **and** deployment `failed`; a new
deployment + approval is required. *Recoverable* (connection offline, policy toggled off, validation stale, flags…) ⇒ attempt
`blocked`, deployment stays `approved`, retry after fixing.

**Never retried blindly.** Deploy jobs run with `max_attempts = 1` and are not requeued by the reaper. Uncertainty is settled by
**asking Salesforce**: a `deployment.reconcile` job (chained with a delay while the remote deploy is in progress, also triggerable
manually) calls `deploy report` on the recorded job id and finalises state. If no remote id was ever recorded the deployment
is failed (`EXECUTION_STATE_UNKNOWN`/`EXECUTION_ABORTED`) and a new request is needed. After 120 polls without a final status
the state is declared unknown rather than guessed. No automatic agent activation exists anywhere.

## Consequences
- A failed or aborted deployment always needs a fresh approval; there is no "retry with the old approval".
- Reconciliation is triggered by the execute job itself (chained while the remote deploy runs), by the **job reaper** when a
  `deployment.execute` worker is lost (it enqueues `deployment.reconcile`; the handler is a no-op unless the deployment is
  really still `deploying`), and manually via `POST /deployments/{id}/reconcile`.
- `SucceededPartial`, `Canceled` and unknown terminal statuses are treated as failed, never as success.

"""deployment.execute / deployment.reconcile — the isolated executor (ADR-0008, Doc 1 §13.1).

Immediately before anything touches Salesforce the worker re-reads *everything* (never trusting request-time state)
and runs :func:`agentforge.domain.approval.evaluate_preflight`. Any violation stops execution safely. Violations that
mean "what was approved is not what would run" also kill the approval; the rest leave it intact for a retry.

Deploys are not idempotent, so they are never retried blindly: the remote job id is persisted the moment Salesforce
returns it (``--async``), and anything uncertain is settled by asking Salesforce (``deploy report``), never by re-running.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from agentforge.db.models import (
    Approval,
    ApprovalRevocation,
    Deployment,
    DeploymentAttempt,
    DeploymentComponent,
    Job,
    Membership,
    Organization,
    Package,
    Project,
    SfConnection,
)
from agentforge.domain.approval import (
    ApprovalBinding,
    ApprovalRecord,
    PreflightFacts,
    evaluate_preflight,
    invalidates_approval,
)
from agentforge.domain.enums import (
    ApprovalDecision,
    ConnectionStatus,
    DeploymentStatus,
    JobType,
    OrgType,
    ProjectStatus,
    Role,
)
from agentforge.domain.environment import TenantPolicy, Violation, is_production
from agentforge.domain.states import deployment_transition
from agentforge.integrations.salesforce import cli
from agentforge.modules.audit import service as audit
from agentforge.modules.deployments import evidence as ev
from agentforge.modules.jobs import service as jobs
from agentforge.modules.projects.service import advance_project_forward
from agentforge.modules.salesforce import runtime
from agentforge.worker.handlers.validation import recompute_package, summarize_deploy_result
from agentforge.worker.runner import JobContext, PermanentJobError, RetryableJobError, register

log = logging.getLogger(__name__)

WAIT_MINUTES = 30  # how long one `deploy report --wait` blocks before the work is handed to the reconciler
RECONCILE_DELAY_SECONDS = 60
MAX_RECONCILE_POLLS = 120  # ≈ 2 hours of polling, then we give up *without guessing* (state unknown)
TERMINAL_OK = frozenset({"Succeeded"})
TERMINAL_FAILED = frozenset({"Failed", "Canceled", "SucceededPartial"})


# ───────────────────────── loading ─────────────────────────


@dataclass
class _Loaded:
    dep: Deployment
    pkg: Package
    conn: runtime.ConnectionSnapshot
    conn_deploy_enabled: bool
    approval: Approval | None
    revoked: bool
    approver_role_now: Role | None
    requester_role_now: Role | None
    policy: TenantPolicy
    evidence: ev.Evidence
    active_attempt: bool

    def facts(
        self, *, recomputed: str | None, live: tuple[str, OrgType] | None, now: datetime | None = None
    ) -> PreflightFacts:
        record: ApprovalRecord | None = None
        if self.approval is not None:
            a = self.approval
            record = ApprovalRecord(
                approval_id=a.id,
                deployment_id=a.deployment_id,
                decision=ApprovalDecision(a.decision),
                binding=ApprovalBinding(
                    deployment_id=a.deployment_id,
                    sf_org_id=a.sf_org_id,
                    connection_id=a.connection_id,
                    package_id=a.package_id,
                    package_checksum=a.package_checksum,
                    approver_id=a.approver_id,
                    approver_role=Role(a.approver_role),
                    validation_run_id=a.validation_run_id,
                ),
                revoked=self.revoked,
            )
        return PreflightFacts(
            deployment_id=self.dep.id,
            deployment_status=DeploymentStatus(self.dep.status),
            deployment_checksum=self.dep.package_checksum,
            deployment_connection_id=self.dep.connection_id,
            deployment_sf_org_id=self.dep.sf_org_id,
            deployment_org_type=OrgType(self.dep.org_type),
            requester_id=self.dep.requested_by,
            approval=record,
            recomputed_package_checksum=recomputed,
            connection_status=ConnectionStatus(self.conn.status),
            connection_sf_org_id=self.conn.sf_org_id,
            connection_org_type=OrgType(self.conn.org_type),
            live_sf_org_id=live[0] if live else None,
            live_org_type=live[1] if live else None,
            granted_scopes=frozenset(self.conn.scopes),
            approver_role_now=self.approver_role_now,
            requester_role_now=self.requester_role_now,
            policy=self.policy,
            connection_deploy_enabled=self.conn_deploy_enabled,
            active_attempt_exists=self.active_attempt,
            template_set_deployable=self.evidence.templates_deployable,
            validation=self.evidence.validation,
            tests=self.evidence.tests,
            now=now,
        )


def _role_now(ts_session: Any, org_id: uuid.UUID, user_id: uuid.UUID | None) -> Role | None:
    if user_id is None:
        return None
    row = ts_session.execute(
        select(Membership.role).where(
            Membership.organization_id == org_id, Membership.user_id == user_id, Membership.status == "active"
        )
    ).scalar_one_or_none()
    return Role(row) if row else None


def _load(ctx: JobContext, dep_id: uuid.UUID) -> _Loaded:
    """One fresh, consistent read of every fact the pre-flight needs."""
    with ctx.scoped() as ts:
        return _load_in(ctx, ts.session, dep_id, lock=False, detach=True)


def _load_in(ctx: JobContext, s: Any, dep_id: uuid.UUID, *, lock: bool, detach: bool) -> _Loaded:
    """Read the pre-flight facts inside ``s``. ``lock`` takes FOR SHARE locks on the org policy and connection rows so
    that a concurrent policy/connection change waits until the caller's transaction ends."""
    dep = s.execute(select(Deployment).where(Deployment.id == dep_id)).scalar_one_or_none()
    if dep is None:
        raise PermanentJobError("Deployment not found.", code="INPUT_NOT_FOUND")
    pkg = s.execute(select(Package).where(Package.id == dep.package_id)).scalar_one()
    conn_q = select(SfConnection).where(SfConnection.id == dep.connection_id)
    org_q = select(Organization).where(Organization.id == ctx.org_id)
    if lock:
        conn_q, org_q = conn_q.with_for_update(read=True), org_q.with_for_update(read=True)
    conn_row = s.execute(conn_q).scalar_one()
    org = s.execute(org_q).scalar_one()
    approval = s.execute(select(Approval).where(Approval.deployment_id == dep.id)).scalar_one_or_none()
    revoked = bool(
        approval
        and s.execute(
            select(ApprovalRevocation.id).where(ApprovalRevocation.approval_id == approval.id)
        ).first()
    )
    loaded = _Loaded(
        dep=dep,
        pkg=pkg,
        conn=runtime.ConnectionSnapshot.of(conn_row),
        conn_deploy_enabled=conn_row.deploy_enabled,
        approval=approval,
        revoked=revoked,
        approver_role_now=_role_now(s, ctx.org_id, approval.approver_id if approval else None),
        requester_role_now=_role_now(s, ctx.org_id, dep.requested_by),
        policy=TenantPolicy(
            production_deployments_enabled=org.production_deployments_enabled,
            allow_self_approval=org.allow_self_approval,
            validation_freshness_hours=org.validation_freshness_hours,
        ),
        evidence=ev.bound(s, pkg, validation_run_id=dep.validation_run_id, test_run_id=dep.test_run_id),
        active_attempt=s.execute(
            select(DeploymentAttempt.id).where(
                DeploymentAttempt.deployment_id == dep.id, DeploymentAttempt.status == "running"
            )
        ).first()
        is not None,
    )
    if detach:
        s.expunge_all()
    return loaded


# ───────────────────────── blocking ─────────────────────────


def _block(
    ctx: JobContext, loaded: _Loaded, violations: list[Violation], *, recomputed: str | None
) -> dict[str, Any]:
    """Record why execution was refused. Kills the approval only for 'what was approved changed' violations."""
    invalidated = invalidates_approval(violations)
    now = datetime.now(UTC)
    codes = [v.code for v in violations]
    with ctx.scoped() as ts:
        s = ts.session
        s.add(
            DeploymentAttempt(
                organization_id=ctx.org_id,
                deployment_id=loaded.dep.id,
                job_id=ctx.job_id,
                status="blocked",
                preflight={
                    "passed": False,
                    "checked_at": now.isoformat(),
                    "violations": [{"code": v.code, "message": v.message} for v in violations],
                    "approval_invalidated": invalidated,
                    "recomputed_checksum": recomputed,
                },
                result={},
                started_at=now,
                finished_at=now,
            )
        )
        dep = s.execute(
            select(Deployment).where(Deployment.id == loaded.dep.id).with_for_update()
        ).scalar_one()
        if invalidated and dep.status == DeploymentStatus.APPROVED.value:
            dep.status = deployment_transition(DeploymentStatus.APPROVED, DeploymentStatus.FAILED).value
            dep.failure_code = next(v.code for v in violations if v.code in _invalidating(violations))
            dep.failure_detail = {"violations": [{"code": v.code, "message": v.message} for v in violations]}
            dep.completed_at, dep.updated_at = now, now
        audit.record(
            s,
            org_id=ctx.org_id,
            actor_id=ctx.user_id,
            event_type="deployment.preflight_blocked",
            target_type="deployment",
            target_id=dep.id,
            payload={"codes": codes, "approval_invalidated": invalidated, "checksum": dep.package_checksum},
        )
    ctx.event(
        "Deployment blocked by pre-flight",
        level="warning",
        data={"codes": codes, "approval_invalidated": invalidated},
    )
    return {"blocked": True, "codes": codes, "approval_invalidated": invalidated}


def _invalidating(violations: list[Violation]) -> set[str]:
    return {v.code for v in violations if invalidates_approval([v])}


# ───────────────────────── execute ─────────────────────────


@register(JobType.DEPLOY_EXECUTE)
def run_execute(ctx: JobContext) -> dict[str, Any]:
    dep_id = uuid.UUID(ctx.payload["deployment_id"])
    loaded = _load(ctx, dep_id)
    recomputed, files = recompute_package(loaded.pkg)

    # Pass 1 — everything we can know without contacting Salesforce. A bad approval never causes org contact.
    early = [
        v
        for v in evaluate_preflight(loaded.facts(recomputed=recomputed, live=None))
        if v.code != "LIVE_IDENTITY_UNVERIFIED"
    ]
    if early:
        return _block(ctx, loaded, early, recomputed=recomputed)

    # Pass 2 — prove the credentials still point at the approved org + environment, then re-judge with live facts.
    try:
        session = runtime.establish(loaded.conn)
    except PermanentJobError as exc:
        return _block(
            ctx, loaded, [Violation(exc.code or "LIVE_IDENTITY_UNVERIFIED", str(exc))], recomputed=recomputed
        )
    except RetryableJobError as exc:
        return _block(ctx, loaded, [Violation("LIVE_IDENTITY_UNVERIFIED", str(exc))], recomputed=recomputed)
    runtime.persist_refresh(ctx, loaded.conn.id, session)
    final = evaluate_preflight(
        loaded.facts(recomputed=recomputed, live=(session.sf_org_id, session.org_type))
    )
    if final:
        return _block(ctx, loaded, final, recomputed=recomputed)

    production = is_production(OrgType(loaded.dep.org_type))
    mode = "quick" if production else "direct"
    sf_validation_job = loaded.evidence.validation_sf_job_id
    if (
        production and not sf_validation_job
    ):  # unreachable: PRODUCTION_VALIDATION_NO_JOB is a pre-flight violation
        return _block(
            ctx,
            loaded,
            [Violation("PRODUCTION_VALIDATION_NO_JOB", "No validated job to quick-deploy.")],
            recomputed=recomputed,
        )

    begun = _begin_attempt(ctx, loaded, mode=mode, recomputed=recomputed, session=session)
    if begun.violations and begun.fresh is not None:
        return _block(ctx, begun.fresh, begun.violations, recomputed=recomputed)
    attempt_id = begun.attempt_id
    if attempt_id is None:
        return _block(
            ctx,
            loaded,
            [
                Violation(
                    "ATTEMPT_ALREADY_ACTIVE", "The deployment is no longer approved or is already executing."
                )
            ],
            recomputed=recomputed,
        )
    try:
        return _run_cli(
            ctx, loaded, attempt_id, files, session, mode=mode, sf_validation_job=sf_validation_job
        )
    except BaseException as exc:  # state must never be left ambiguous
        log.exception("deployment execution aborted", extra={"extra_fields": {"deployment_id": str(dep_id)}})
        _abort_unknown(ctx, dep_id, attempt_id, exc)
        raise PermanentJobError(
            "Deployment execution aborted unexpectedly; state is being reconciled.", code="EXECUTION_ABORTED"
        ) from exc


@dataclass
class _Begun:
    attempt_id: uuid.UUID | None = None
    violations: list[Violation] | None = None
    fresh: _Loaded | None = None


def _begin_attempt(
    ctx: JobContext, loaded: _Loaded, *, mode: str, recomputed: str | None, session: runtime.OrgSession
) -> _Begun:
    """approved → deploying + a *running* attempt, atomically. The DB re-verifies the binding and revocation here.

    The row lock on the deployment is taken first, then every database-derived fact (tenant policy, connection flags,
    approver/requester roles, evidence freshness) is read again under it and judged once more: the network round trips
    between the first read and this point must not let a policy change, demotion or disconnect slip past.
    """
    now = datetime.now(UTC)
    try:
        with ctx.scoped() as ts:
            s = ts.session
            dep = s.execute(
                select(Deployment).where(Deployment.id == loaded.dep.id).with_for_update()
            ).scalar_one()
            if dep.status != DeploymentStatus.APPROVED.value:
                return _Begun()
            fresh = _load_in(ctx, s, dep.id, lock=True, detach=False)
            again = evaluate_preflight(
                fresh.facts(recomputed=recomputed, live=(session.sf_org_id, session.org_type))
            )
            if again:
                s.expunge_all()
                return _Begun(violations=again, fresh=fresh)
            attempt = DeploymentAttempt(
                organization_id=ctx.org_id,
                deployment_id=dep.id,
                job_id=ctx.job_id,
                status="running",
                mode=mode,
                preflight={
                    "passed": True,
                    "checked_at": now.isoformat(),
                    "recomputed_checksum": recomputed,
                    "approved_checksum": loaded.dep.package_checksum,
                    "live_sf_org_id": session.sf_org_id,
                    "live_org_type": session.org_type.value,
                    "approver_id": str(loaded.approval.approver_id) if loaded.approval else None,
                    "approver_role": loaded.approval.approver_role if loaded.approval else None,
                    "validation_run_id": str(loaded.dep.validation_run_id)
                    if loaded.dep.validation_run_id
                    else None,
                    "test_run_id": str(loaded.dep.test_run_id) if loaded.dep.test_run_id else None,
                },
                result={},
                started_at=now,
            )
            s.add(attempt)
            s.flush()
            dep.status = deployment_transition(DeploymentStatus.APPROVED, DeploymentStatus.DEPLOYING).value
            dep.updated_at = now
            s.flush()  # trigger: approval bound to this deployment/org/checksum and not revoked
            audit.record(
                s,
                org_id=ctx.org_id,
                actor_id=ctx.user_id,
                event_type="deployment.started",
                target_type="deployment",
                target_id=dep.id,
                payload={
                    "mode": mode,
                    "checksum": dep.package_checksum,
                    "sf_org_id": dep.sf_org_id,
                    "attempt_id": str(attempt.id),
                },
            )
            return _Begun(attempt_id=attempt.id)
    except (
        DBAPIError
    ):  # unique running attempt, or the database refused the transition (e.g. revoked in the meantime)
        return _Begun()


def _run_cli(
    ctx: JobContext,
    loaded: _Loaded,
    attempt_id: uuid.UUID,
    files: dict[str, bytes],
    session: runtime.OrgSession,
    *,
    mode: str,
    sf_validation_job: str | None,
) -> dict[str, Any]:
    dep_id = loaded.dep.id
    ctx.event("Executing deployment", data={"mode": mode, "org_type": session.org_type.value})
    with cli.workspace(files) as ws:
        version = cli.get_runner().run(cli.cli_version(), cwd=ws.project, env=ws.env(), timeout=60)
        login = cli.run_json(
            ws,
            cli.login_access_token(instance_url=session.instance_url, alias=ws.alias),
            access_token=session.access_token,
            timeout=120,
        )
        if not login.ok:
            _finalize(
                ctx,
                dep_id,
                attempt_id,
                ok=False,
                code="CLI_LOGIN_FAILED",
                message="The Salesforce CLI could not authenticate.",
                result={},
                tail=login.raw_tail,
            )
            return {"succeeded": False, "code": "CLI_LOGIN_FAILED"}
        if mode == "quick":
            if (
                sf_validation_job is None
            ):  # unreachable: PRODUCTION_VALIDATION_NO_JOB is a pre-flight violation
                raise PermanentJobError(
                    "No validated job to quick-deploy.", code="PRODUCTION_VALIDATION_NO_JOB"
                )
            start = cli.run_json(
                ws,
                cli.deploy_quick(
                    alias=ws.alias, job_id=sf_validation_job, api_version=session.api_version, async_run=True
                ),
            )
        else:
            start = cli.run_json(
                ws,
                cli.deploy_start(
                    alias=ws.alias,
                    source_dir="force-app",
                    api_version=session.api_version,
                    test_level="NoTestRun",
                    async_run=True,
                ),
            )
        remote_id = str(start.result.get("id") or "")
        if not start.ok or not remote_id:
            # An explicit CLI error means nothing started. A timeout / unreadable answer means we cannot know: say so
            # loudly (never retried blindly) so an operator checks the org's deployment status before requesting again.
            unknown = start.ambiguous and not remote_id
            code = "DEPLOY_STATE_UNKNOWN" if unknown else "DEPLOY_START_FAILED"
            _finalize(
                ctx,
                dep_id,
                attempt_id,
                ok=False,
                code=code,
                message=(
                    "Salesforce did not answer the deployment start request, so it is UNKNOWN whether a deployment "
                    "was started. Check Setup > Deployment Status in the target org before requesting a new deployment."
                    if unknown
                    else start.message or "Salesforce did not start the deployment."
                ),
                result={**start.result, "remote_state_unknown": unknown},
                tail=start.raw_tail,
            )
            return {"succeeded": False, "code": code}
        _record_remote(ctx, attempt_id, remote_id, (version.stdout or "").strip()[:40])
        ctx.event("Salesforce accepted the deployment", data={"sf_deploy_job_id": remote_id})
        report = cli.run_json(
            ws,
            cli.deploy_report(alias=ws.alias, job_id=remote_id, wait_minutes=WAIT_MINUTES),
            timeout=(WAIT_MINUTES + 2) * 60,
        )
    return _settle(ctx, dep_id, attempt_id, report, polls=0)


def _classify(report: cli.CliOutcome) -> str:
    status = str(report.result.get("status") or "")
    if status in TERMINAL_OK:
        errors = report.result.get("numberComponentErrors")
        return "failed" if isinstance(errors, int) and errors > 0 else "succeeded"
    if status in TERMINAL_FAILED:
        return "failed"
    return "pending"  # unknown / in progress / CLI hiccup — never assume success OR failure


def _settle(
    ctx: JobContext, dep_id: uuid.UUID, attempt_id: uuid.UUID, report: cli.CliOutcome, *, polls: int
) -> dict[str, Any]:
    verdict = _classify(report)
    if verdict == "pending":
        if polls + 1 > MAX_RECONCILE_POLLS:
            _finalize(
                ctx,
                dep_id,
                attempt_id,
                ok=False,
                code="REMOTE_STATE_UNKNOWN",
                message="Salesforce did not report a final status; check the org's Deployment Status page before retrying.",
                result=report.result,
                tail=report.raw_tail,
            )
            return {"succeeded": False, "code": "REMOTE_STATE_UNKNOWN"}
        _schedule_reconcile(ctx, dep_id, attempt_id, polls + 1)
        return {"pending": True, "polls": polls + 1}
    ok = verdict == "succeeded"
    _finalize(
        ctx,
        dep_id,
        attempt_id,
        ok=ok,
        code=None if ok else "DEPLOY_FAILED",
        message=report.message,
        result=report.result,
        tail=report.raw_tail,
    )
    return {"succeeded": ok}


def _record_remote(ctx: JobContext, attempt_id: uuid.UUID, remote_id: str, cli_version: str) -> None:
    with ctx.scoped() as ts:
        a = ts.session.execute(
            select(DeploymentAttempt).where(DeploymentAttempt.id == attempt_id)
        ).scalar_one()
        a.sf_deploy_job_id, a.cli_version = remote_id, cli_version


def _schedule_reconcile(ctx: JobContext, dep_id: uuid.UUID, attempt_id: uuid.UUID, polls: int) -> None:
    with ctx.scoped() as ts:
        jobs.enqueue(
            ts.session,
            org_id=ctx.org_id,
            job_type=JobType.DEPLOY_RECONCILE,
            created_by=ctx.user_id,
            idempotency_key=f"reconcile:{attempt_id}:{polls}",
            payload={"deployment_id": str(dep_id), "polls": polls},
            delay_seconds=RECONCILE_DELAY_SECONDS,
        )
    ctx.event("Deployment still running in Salesforce; will check again", data={"polls": polls})


def _components(result: dict[str, Any]) -> list[tuple[str, str, str, str | None]]:
    raw = result.get("details")
    details: dict[str, Any] = raw if isinstance(raw, dict) else {}
    out: list[tuple[str, str, str, str | None]] = []
    for key, status in (("componentSuccesses", "deployed"), ("componentFailures", "failed")):
        items = details.get(key) or []
        for item in items if isinstance(items, list) else [items]:
            if isinstance(item, dict) and item.get("fullName"):
                out.append(
                    (
                        str(item.get("componentType") or "Unknown")[:80],
                        str(item["fullName"])[:255],
                        status,
                        (str(item["problem"])[:2000] if item.get("problem") else None),
                    )
                )
    return out[:500]


def _finalize(
    ctx: JobContext,
    dep_id: uuid.UUID,
    attempt_id: uuid.UUID,
    *,
    ok: bool,
    code: str | None,
    message: str,
    result: dict[str, Any],
    tail: str,
) -> None:
    """Settle attempt + deployment exactly once (idempotent: terminal deployments are left alone)."""
    now = datetime.now(UTC)
    summary = summarize_deploy_result(result)
    with ctx.scoped() as ts:
        s = ts.session
        dep = s.execute(select(Deployment).where(Deployment.id == dep_id).with_for_update()).scalar_one()
        attempt = s.execute(select(DeploymentAttempt).where(DeploymentAttempt.id == attempt_id)).scalar_one()
        if dep.status != DeploymentStatus.DEPLOYING.value or attempt.status != "running":
            return
        attempt.status = "succeeded" if ok else "failed"
        attempt.finished_at = now
        attempt.result = {"summary": summary, "message": message, "tail": "" if ok else tail[-1500:]}
        if not ok:
            attempt.error = {"code": code, "message": message}
        for ctype, full_name, status, problem in _components(result):
            s.add(
                DeploymentComponent(
                    organization_id=ctx.org_id,
                    attempt_id=attempt.id,
                    component_type=ctype,
                    full_name=full_name,
                    status=status,
                    problem=problem,
                )
            )
        target = DeploymentStatus.SUCCEEDED if ok else DeploymentStatus.FAILED
        dep.status = deployment_transition(DeploymentStatus.DEPLOYING, target).value
        dep.completed_at, dep.updated_at = now, now
        if not ok:
            dep.failure_code = code or "DEPLOY_FAILED"
            dep.failure_detail = {"message": message, "summary": summary}
        else:
            project = s.execute(select(Project).where(Project.id == dep.project_id)).scalar_one()
            advance_project_forward(project, ProjectStatus.DEPLOYED)
        audit.record(
            s,
            org_id=ctx.org_id,
            actor_id=ctx.user_id,
            event_type="deployment.succeeded" if ok else "deployment.failed",
            target_type="deployment",
            target_id=dep.id,
            payload={
                "checksum": dep.package_checksum,
                "sf_org_id": dep.sf_org_id,
                "org_type": dep.org_type,
                "sf_deploy_job_id": attempt.sf_deploy_job_id,
                "code": code,
                "components_total": summary.get("components_total"),
            },
        )
    ctx.event("Deployment finished", data={"succeeded": ok, "code": code})


def _abort_unknown(ctx: JobContext, dep_id: uuid.UUID, attempt_id: uuid.UUID, exc: BaseException) -> None:
    """Unexpected failure after the deployment started. If Salesforce gave us a job id we hand over to the reconciler
    (which asks Salesforce); if not, nothing is known to have started on the remote side → fail without retrying."""
    try:
        with ctx.scoped() as ts:
            remote = ts.session.execute(
                select(DeploymentAttempt.sf_deploy_job_id).where(DeploymentAttempt.id == attempt_id)
            ).scalar_one_or_none()
        if remote:
            _schedule_reconcile(ctx, dep_id, attempt_id, 1)
        else:
            _finalize(
                ctx,
                dep_id,
                attempt_id,
                ok=False,
                code="EXECUTION_ABORTED",
                message=f"Execution aborted before Salesforce accepted a deployment ({type(exc).__name__}).",
                result={},
                tail="",
            )
    except Exception:
        ctx.event("Could not settle deployment state after an abort", level="error")


# ───────────────────────── reconcile ─────────────────────────


@register(JobType.DEPLOY_RECONCILE)
def run_reconcile(ctx: JobContext) -> dict[str, Any]:
    """Settle a deployment left ``deploying`` (job crashed / still running remotely) by *asking Salesforce*."""
    dep_id = uuid.UUID(ctx.payload["deployment_id"])
    polls = int(ctx.payload.get("polls", 0))
    with ctx.scoped() as ts:
        s = ts.session
        dep = s.execute(select(Deployment).where(Deployment.id == dep_id)).scalar_one_or_none()
        if dep is None or dep.status != DeploymentStatus.DEPLOYING.value:
            return {"noop": "deployment is not in progress"}
        attempt = s.execute(
            select(DeploymentAttempt).where(
                DeploymentAttempt.deployment_id == dep_id, DeploymentAttempt.status == "running"
            )
        ).scalar_one_or_none()
        owner_job_status = (
            s.execute(select(Job.status).where(Job.id == attempt.job_id)).scalar_one_or_none()
            if attempt and attempt.job_id
            else None
        )
        conn_row = s.execute(select(SfConnection).where(SfConnection.id == dep.connection_id)).scalar_one()
        conn = runtime.ConnectionSnapshot.of(conn_row)
        attempt_id = attempt.id if attempt else None
        remote_id = attempt.sf_deploy_job_id if attempt else None
        s.expunge_all()
    if attempt_id is None:
        raise PermanentJobError(
            "A deploying deployment has no running attempt; manual review required.",
            code="INCONSISTENT_STATE",
        )
    if owner_job_status == "running":
        return {"noop": "the execution job is still running"}
    if not remote_id:
        _finalize(
            ctx,
            dep_id,
            attempt_id,
            ok=False,
            code="EXECUTION_STATE_UNKNOWN",
            message="No Salesforce deployment id was recorded; check the org's Deployment Status page before requesting a new deployment.",
            result={},
            tail="",
        )
        return {"succeeded": False, "code": "EXECUTION_STATE_UNKNOWN"}
    session = runtime.establish(conn)  # also proves we are talking to the approved org
    runtime.persist_refresh(ctx, conn.id, session)
    with cli.workspace({}) as ws:
        login = cli.run_json(
            ws,
            cli.login_access_token(instance_url=session.instance_url, alias=ws.alias),
            access_token=session.access_token,
            timeout=120,
        )
        if not login.ok:
            raise RetryableJobError("The Salesforce CLI could not authenticate; will retry.")
        report = cli.run_json(ws, cli.deploy_report(alias=ws.alias, job_id=remote_id))
    return _settle(ctx, dep_id, attempt_id, report, polls=polls)

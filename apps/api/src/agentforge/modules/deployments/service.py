"""Deployment request → approval → execution orchestration (ADR-0008; Doc 1 §7.2/§13.1, strict).

The approval stores the complete binding tuple (deployment id, target org id, connection id, package id + checksum,
validation run). Every state change takes a row lock on the deployment first, so approve / revoke / execute can never
interleave. Authorization is also enforced again by DB triggers and, finally, by the worker's pre-flight.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from agentforge.core.deps import Ctx
from agentforge.core.errors import Conflict, Forbidden, GateViolation, NotFound, PreconditionFailed
from agentforge.db.models import (
    Approval,
    ApprovalRevocation,
    Deployment,
    DeploymentAttempt,
    DeploymentComponent,
    Job,
    Package,
    Project,
    SfConnection,
)
from agentforge.domain.approval import approval_request_violations
from agentforge.domain.enums import (
    ApprovalDecision,
    ConnectionStatus,
    DeploymentStatus,
    JobType,
    OrgType,
    ProjectStatus,
    Role,
)
from agentforge.domain.environment import Violation, is_production, production_violations
from agentforge.domain.permissions import Permission, has_permission
from agentforge.domain.states import deployment_transition
from agentforge.modules.audit import service as audit
from agentforge.modules.deployments import evidence as ev
from agentforge.modules.deployments.schemas import (
    ApprovalOut,
    AttemptOut,
    Blocker,
    ComponentOut,
    DeploymentCreate,
    DeploymentDetail,
)
from agentforge.modules.generation.router import get_package
from agentforge.modules.jobs import service as jobs
from agentforge.modules.projects import service as project_service
from agentforge.modules.validation.router import resolve_connection

OPEN_STATUSES = ("draft", "pending_approval", "approved", "deploying")


# ───────────────────────── loading ─────────────────────────


def get_deployment(ctx: Ctx, deployment_id: uuid.UUID, *, lock: bool = False) -> Deployment:
    q = select(Deployment).where(Deployment.id == deployment_id)
    if lock:
        q = q.with_for_update()
    row = ctx.session.execute(q).scalar_one_or_none()
    if row is None:
        raise NotFound("Deployment not found.", code="DEPLOYMENT_NOT_FOUND")
    return row


def _approval_of(ctx: Ctx, deployment_id: uuid.UUID) -> Approval | None:
    return ctx.session.execute(
        select(Approval).where(Approval.deployment_id == deployment_id)
    ).scalar_one_or_none()


def _revocation_of(ctx: Ctx, approval_id: uuid.UUID) -> ApprovalRevocation | None:
    return ctx.session.execute(
        select(ApprovalRevocation).where(ApprovalRevocation.approval_id == approval_id)
    ).scalar_one_or_none()


def _status(dep: Deployment) -> DeploymentStatus:
    return DeploymentStatus(dep.status)


def _move(dep: Deployment, target: DeploymentStatus) -> None:
    dep.status = deployment_transition(_status(dep), target).value
    dep.updated_at = datetime.now(UTC)


# ───────────────────────── gates ─────────────────────────


def gate_violations(
    ctx: Ctx, *, dep_org_type: str, conn: SfConnection, pkg: Package, sf_org_id: str, evidence: ev.Evidence
) -> list[Violation]:
    """Conditions derivable from the database (no live Salesforce contact). The worker re-checks all of them live."""
    found: list[Violation] = []
    if pkg.status == "superseded":
        found.append(Violation("PACKAGE_SUPERSEDED", "A newer package replaced this one."))
    if not evidence.templates_deployable:
        found.append(
            Violation(
                "TEMPLATES_UNVERIFIED",
                "This package uses templates the Salesforce CLI has not yet accepted (ADR-0010); run an agent validation first.",
            )
        )
    if is_production(OrgType(dep_org_type)):
        found.extend(
            production_violations(
                policy=ctx.policy,
                connection_deploy_enabled=conn.deploy_enabled,
                package_checksum=pkg.checksum,
                sf_org_id=sf_org_id,
                validation=evidence.validation,
                tests=evidence.tests,
            )
        )
    return found


def _raise_if(violations: list[Violation], message: str) -> None:
    if violations:
        raise GateViolation(message, [(v.code, v.message) for v in violations])


def _connection_of(ctx: Ctx, dep: Deployment) -> SfConnection:
    conn = ctx.session.execute(select(SfConnection).where(SfConnection.id == dep.connection_id)).scalar_one()
    drift: list[Violation] = []
    if conn.status != ConnectionStatus.CONNECTED.value:
        drift.append(Violation("CONNECTION_NOT_CONNECTED", f"The connection is {conn.status}."))
    if conn.sf_org_id != dep.sf_org_id:
        drift.append(Violation("CONNECTION_ORG_CHANGED", "The connection now points at a different org."))
    if conn.org_type != dep.org_type:
        drift.append(Violation("CONNECTION_ORG_TYPE_CHANGED", "The org's environment type changed."))
    _raise_if(drift, "The target connection no longer matches this deployment.")
    return conn


def _package_of(ctx: Ctx, dep: Deployment) -> Package:
    return get_package(ctx, dep.package_id)


def _bound_evidence(ctx: Ctx, dep: Deployment, pkg: Package) -> ev.Evidence:
    return ev.bound(ctx.session, pkg, validation_run_id=dep.validation_run_id, test_run_id=dep.test_run_id)


# ───────────────────────── commands ─────────────────────────


def create(ctx: Ctx, project_id: uuid.UUID, body: DeploymentCreate, idem: str | None) -> Deployment:
    ctx.require(Permission.DEPLOYMENTS_REQUEST)
    project: Project = project_service.get_project(ctx, project_id)
    if idem:
        existing = ctx.session.execute(
            select(Deployment).where(Deployment.idempotency_key == idem)
        ).scalar_one_or_none()
        if existing is not None:
            return existing
    pkg = get_package(ctx, body.package_id)
    if pkg.project_id != project.id:
        raise NotFound("Package not found in this project.", code="PACKAGE_NOT_FOUND")
    if pkg.status == "superseded":
        raise PreconditionFailed("This package was superseded by a newer one.", code="PACKAGE_SUPERSEDED")
    if pkg.status != "valid":
        raise PreconditionFailed("Run static validation on this package first.", code="PACKAGE_NOT_VALID")
    conn = resolve_connection(ctx, project, body.connection_id)
    open_ = ctx.session.execute(
        select(Deployment.id).where(
            Deployment.package_id == pkg.id,
            Deployment.connection_id == conn.id,
            Deployment.status.in_(OPEN_STATUSES),
        )
    ).first()
    if open_ is not None:
        raise Conflict(
            "An open deployment already exists for this package and org.", code="DEPLOYMENT_ALREADY_OPEN"
        )
    evidence = ev.current(ctx.session, pkg, sf_org_id=conn.sf_org_id)
    _raise_if(
        gate_violations(
            ctx, dep_org_type=conn.org_type, conn=conn, pkg=pkg, sf_org_id=conn.sf_org_id, evidence=evidence
        ),
        "This deployment cannot be requested yet.",
    )
    dep = Deployment(
        organization_id=ctx.org_id,
        project_id=project.id,
        package_id=pkg.id,
        package_checksum=pkg.checksum,
        connection_id=conn.id,
        sf_org_id=conn.sf_org_id,
        org_type=conn.org_type,
        status=DeploymentStatus.DRAFT.value,
        requested_by=ctx.user.id,
        validation_run_id=evidence.validation_run_id,
        test_run_id=evidence.test_run_id,
        idempotency_key=idem,
        notes=body.notes,
    )
    ctx.session.add(dep)
    try:
        ctx.session.flush()
    except IntegrityError as exc:  # concurrent duplicate idempotency key
        raise Conflict("Duplicate request.", code="DUPLICATE_REQUEST") from exc
    audit.record_ctx(
        ctx,
        "deployment.requested",
        "deployment",
        dep.id,
        {
            "package_id": str(pkg.id),
            "checksum": pkg.checksum,
            "connection_id": str(conn.id),
            "sf_org_id": conn.sf_org_id,
            "org_type": conn.org_type,
            "validation_run_id": str(dep.validation_run_id) if dep.validation_run_id else None,
            "test_run_id": str(dep.test_run_id) if dep.test_run_id else None,
        },
    )
    return dep


def submit(ctx: Ctx, deployment_id: uuid.UUID) -> Deployment:
    ctx.require(Permission.DEPLOYMENTS_REQUEST)
    dep = get_deployment(ctx, deployment_id, lock=True)
    if _status(dep) is not DeploymentStatus.DRAFT:
        raise PreconditionFailed("Only draft deployments can be submitted.", code="DEPLOYMENT_NOT_DRAFT")
    pkg = _package_of(ctx, dep)
    conn = _connection_of(ctx, dep)
    # While still a draft the evidence binding may be refreshed; from submission on it is frozen into the approval.
    evidence = ev.current(ctx.session, pkg, sf_org_id=dep.sf_org_id)
    _raise_if(
        gate_violations(
            ctx, dep_org_type=dep.org_type, conn=conn, pkg=pkg, sf_org_id=dep.sf_org_id, evidence=evidence
        ),
        "This deployment cannot be submitted yet.",
    )
    dep.validation_run_id, dep.test_run_id = evidence.validation_run_id, evidence.test_run_id
    _move(dep, DeploymentStatus.PENDING_APPROVAL)
    dep.submitted_at = datetime.now(UTC)
    project = project_service.get_project(ctx, dep.project_id)
    project_service.advance_project_forward(project, ProjectStatus.PENDING_APPROVAL)
    ctx.session.flush()
    audit.record_ctx(ctx, "deployment.submitted", "deployment", dep.id, {"checksum": dep.package_checksum})
    return dep


def _binding_payload(dep: Deployment) -> dict[str, Any]:
    return {
        "package_id": str(dep.package_id),
        "checksum": dep.package_checksum,
        "connection_id": str(dep.connection_id),
        "sf_org_id": dep.sf_org_id,
        "org_type": dep.org_type,
        "validation_run_id": str(dep.validation_run_id) if dep.validation_run_id else None,
    }


def _new_approval(ctx: Ctx, dep: Deployment, decision: ApprovalDecision, comments: str | None) -> Approval:
    approval = Approval(
        organization_id=ctx.org_id,
        deployment_id=dep.id,
        approver_id=ctx.user.id,
        approver_role=ctx.role.value,
        decision=decision.value,
        package_id=dep.package_id,
        package_checksum=dep.package_checksum,
        connection_id=dep.connection_id,
        sf_org_id=dep.sf_org_id,
        validation_run_id=dep.validation_run_id,
        comments=comments,
    )
    ctx.session.add(approval)
    ctx.session.flush()
    return approval


def approve(ctx: Ctx, deployment_id: uuid.UUID, comments: str | None) -> Deployment:
    ctx.require(Permission.DEPLOYMENTS_APPROVE)
    dep = get_deployment(ctx, deployment_id, lock=True)
    violations = approval_request_violations(
        approver_id=ctx.user.id,
        approver_role=ctx.role,
        requester_id=dep.requested_by,
        org_type=OrgType(dep.org_type),
        policy=ctx.policy,
        deployment_status=_status(dep),
    )
    pkg = _package_of(ctx, dep)
    conn = _connection_of(ctx, dep)
    if pkg.checksum != dep.package_checksum:  # defence in depth; the DB trigger also pins this
        violations.append(
            Violation("CHECKSUM_CHANGED_AFTER_APPROVAL", "The package no longer matches the request.")
        )
    violations += gate_violations(
        ctx,
        dep_org_type=dep.org_type,
        conn=conn,
        pkg=pkg,
        sf_org_id=dep.sf_org_id,
        evidence=_bound_evidence(ctx, dep, pkg),
    )
    _raise_if(violations, "This deployment cannot be approved.")
    _new_approval(ctx, dep, ApprovalDecision.APPROVED, comments)
    _move(dep, DeploymentStatus.APPROVED)
    dep.decided_at = datetime.now(UTC)
    ctx.session.flush()
    audit.record_ctx(
        ctx,
        "approval.approved",
        "deployment",
        dep.id,
        {**_binding_payload(dep), "approver_role": ctx.role.value},
    )
    return dep


def reject(ctx: Ctx, deployment_id: uuid.UUID, comments: str) -> Deployment:
    ctx.require(Permission.DEPLOYMENTS_APPROVE)
    dep = get_deployment(ctx, deployment_id, lock=True)
    if _status(dep) is not DeploymentStatus.PENDING_APPROVAL:
        raise PreconditionFailed(
            "Only deployments pending approval can be rejected.", code="DEPLOYMENT_NOT_PENDING"
        )
    _new_approval(ctx, dep, ApprovalDecision.REJECTED, comments)
    _move(dep, DeploymentStatus.REJECTED)
    dep.decided_at = dep.completed_at = datetime.now(UTC)
    ctx.session.flush()
    audit.record_ctx(
        ctx, "approval.rejected", "deployment", dep.id, {**_binding_payload(dep), "comments": comments}
    )
    return dep


def revoke(ctx: Ctx, deployment_id: uuid.UUID, reason: str) -> Deployment:
    ctx.require(Permission.DEPLOYMENTS_APPROVE)
    dep = get_deployment(ctx, deployment_id, lock=True)
    if _status(dep) is not DeploymentStatus.APPROVED:
        raise PreconditionFailed(
            "Only an approved deployment that has not started executing can be revoked.",
            code="DEPLOYMENT_NOT_REVOCABLE",
        )
    approval = _approval_of(ctx, dep.id)
    if (
        approval is None or approval.decision != ApprovalDecision.APPROVED.value
    ):  # unreachable unless data was tampered with
        raise PreconditionFailed("No approval to revoke.", code="APPROVAL_MISSING")
    ctx.session.add(
        ApprovalRevocation(
            organization_id=ctx.org_id, approval_id=approval.id, revoked_by=ctx.user.id, reason=reason
        )
    )
    _move(dep, DeploymentStatus.FAILED)
    dep.failure_code, dep.failure_detail = (
        "APPROVAL_REVOKED",
        {"reason": reason, "revoked_by": str(ctx.user.id)},
    )
    dep.completed_at = datetime.now(UTC)
    ctx.session.flush()
    audit.record_ctx(
        ctx, "approval.revoked", "deployment", dep.id, {**_binding_payload(dep), "reason": reason}
    )
    return dep


def _can_run(role: Role) -> bool:
    return has_permission(role, Permission.DEPLOYMENTS_REQUEST) or has_permission(
        role, Permission.DEPLOYMENTS_APPROVE
    )


def _active_job(ctx: Ctx, dep_id: uuid.UUID, types: tuple[JobType, ...]) -> Job | None:
    return ctx.session.execute(
        select(Job)
        .where(
            Job.job_type.in_([t.value for t in types]),
            Job.status.in_(("queued", "running")),
            Job.payload["deployment_id"].as_string() == str(dep_id),
        )
        .limit(1)
    ).scalar_one_or_none()


def request_execution(ctx: Ctx, deployment_id: uuid.UUID, idem: str | None) -> tuple[Deployment, Job]:
    if not _can_run(ctx.role):
        raise Forbidden("Your role cannot start deployments.", code="PERMISSION_DENIED")
    dep = get_deployment(ctx, deployment_id, lock=True)
    if _status(dep) is not DeploymentStatus.APPROVED:
        raise PreconditionFailed(
            "Only an approved deployment can be executed.", code="DEPLOYMENT_NOT_APPROVED"
        )
    if ctx.session.execute(
        select(DeploymentAttempt.id).where(
            DeploymentAttempt.deployment_id == dep.id, DeploymentAttempt.status == "running"
        )
    ).first():
        raise Conflict("An execution attempt is already running.", code="ATTEMPT_ALREADY_ACTIVE")
    if (active := _active_job(ctx, dep.id, (JobType.DEPLOY_EXECUTE,))) is not None:
        if idem is not None and active.idempotency_key == idem:
            return dep, active
        raise Conflict("An execution is already queued for this deployment.", code="EXECUTION_ALREADY_QUEUED")
    pkg = _package_of(ctx, dep)
    conn = _connection_of(ctx, dep)
    _raise_if(
        gate_violations(
            ctx,
            dep_org_type=dep.org_type,
            conn=conn,
            pkg=pkg,
            sf_org_id=dep.sf_org_id,
            evidence=_bound_evidence(ctx, dep, pkg),
        ),
        "This deployment cannot be executed right now.",
    )
    job, created = jobs.enqueue(
        ctx.session,
        org_id=ctx.org_id,
        job_type=JobType.DEPLOY_EXECUTE,
        created_by=ctx.user.id,
        idempotency_key=idem,
        max_attempts=1,  # never auto-retried: a deploy is not idempotent
        payload={"deployment_id": str(dep.id)},
    )
    if created:
        audit.record_ctx(
            ctx,
            "deployment.execution_requested",
            "deployment",
            dep.id,
            {"job_id": str(job.id), **_binding_payload(dep)},
        )
    return dep, job


def request_reconcile(ctx: Ctx, deployment_id: uuid.UUID, idem: str | None) -> tuple[Deployment, Job]:
    if not _can_run(ctx.role):
        raise Forbidden("Your role cannot reconcile deployments.", code="PERMISSION_DENIED")
    dep = get_deployment(ctx, deployment_id, lock=True)
    if _status(dep) is not DeploymentStatus.DEPLOYING:
        raise PreconditionFailed(
            "Only a deployment in progress can be reconciled.", code="DEPLOYMENT_NOT_DEPLOYING"
        )
    attempt = ctx.session.execute(
        select(DeploymentAttempt)
        .where(DeploymentAttempt.deployment_id == dep.id)
        .order_by(DeploymentAttempt.started_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if attempt is not None and attempt.job_id is not None:
        running = ctx.session.execute(select(Job.status).where(Job.id == attempt.job_id)).scalar_one_or_none()
        if running == "running":
            raise Conflict("The execution job is still running.", code="EXECUTION_IN_PROGRESS")
    if (_active_job(ctx, dep.id, (JobType.DEPLOY_RECONCILE,))) is not None:
        raise Conflict("A reconciliation is already queued.", code="RECONCILE_ALREADY_QUEUED")
    job, created = jobs.enqueue(
        ctx.session,
        org_id=ctx.org_id,
        job_type=JobType.DEPLOY_RECONCILE,
        created_by=ctx.user.id,
        idempotency_key=idem,
        payload={"deployment_id": str(dep.id), "polls": 0},
    )
    if created:
        audit.record_ctx(ctx, "deployment.reconcile_requested", "deployment", dep.id, {"job_id": str(job.id)})
    return dep, job


# ───────────────────────── read models ─────────────────────────


def approval_out(ctx: Ctx, approval: Approval) -> ApprovalOut:
    rev = _revocation_of(ctx, approval.id)
    base = {c: getattr(approval, c) for c in ApprovalOut.model_fields if hasattr(approval, c)}
    return ApprovalOut(
        **base,
        revoked=rev is not None,
        revoked_by=rev.revoked_by if rev else None,
        revoked_at=rev.created_at if rev else None,
        revoke_reason=rev.reason if rev else None,
    )


def attempts_out(ctx: Ctx, dep_id: uuid.UUID) -> list[AttemptOut]:
    out: list[AttemptOut] = []
    attempts = ctx.session.execute(
        select(DeploymentAttempt)
        .where(DeploymentAttempt.deployment_id == dep_id)
        .order_by(DeploymentAttempt.started_at.desc())
    ).scalars()
    for a in attempts:
        comps = ctx.session.execute(
            select(DeploymentComponent)
            .where(DeploymentComponent.attempt_id == a.id)
            .order_by(DeploymentComponent.full_name)
        ).scalars()
        model = AttemptOut.model_validate(a)
        model.components = [ComponentOut.model_validate(c) for c in comps]
        out.append(model)
    return out


def blockers_of(ctx: Ctx, dep: Deployment) -> list[Blocker]:
    """Why execution would be refused *right now* according to the database (the worker re-checks live)."""
    if _status(dep) not in (
        DeploymentStatus.DRAFT,
        DeploymentStatus.PENDING_APPROVAL,
        DeploymentStatus.APPROVED,
    ):
        return []
    try:
        pkg = _package_of(ctx, dep)
        conn = _connection_of(ctx, dep)
    except GateViolation as exc:
        return [Blocker(code=c, message=m) for c, m in exc.violations]
    evidence = (
        ev.current(ctx.session, pkg, sf_org_id=dep.sf_org_id)
        if _status(dep) is DeploymentStatus.DRAFT
        else _bound_evidence(ctx, dep, pkg)
    )
    found = gate_violations(
        ctx, dep_org_type=dep.org_type, conn=conn, pkg=pkg, sf_org_id=dep.sf_org_id, evidence=evidence
    )
    return [Blocker(code=v.code, message=v.message) for v in found]


def detail(ctx: Ctx, dep: Deployment) -> DeploymentDetail:
    approval = _approval_of(ctx, dep.id)
    d = DeploymentDetail.model_validate(dep)
    d.approval = approval_out(ctx, approval) if approval else None
    d.attempts = attempts_out(ctx, dep.id)
    d.blockers = blockers_of(ctx, dep)
    return d

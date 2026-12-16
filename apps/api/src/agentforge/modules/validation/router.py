from __future__ import annotations

import uuid

from fastapi import APIRouter, status
from sqlalchemy import select

from agentforge.core.deps import IdempotencyKey, TenantCtx
from agentforge.core.errors import NotFound, PreconditionFailed
from agentforge.db.models import Package, Project, SfConnection, ValidationRun
from agentforge.domain.enums import ConnectionStatus, JobType, OrgType
from agentforge.domain.permissions import Permission
from agentforge.modules.audit import service as audit
from agentforge.modules.generation.router import get_package
from agentforge.modules.jobs import service as jobs
from agentforge.modules.projects import service as project_service
from agentforge.modules.validation.schemas import ValidateRequest, ValidationRunOut

router = APIRouter(tags=["validation"])


def get_run(ctx: TenantCtx, run_id: uuid.UUID) -> ValidationRun:
    row = ctx.session.execute(select(ValidationRun).where(ValidationRun.id == run_id)).scalar_one_or_none()
    if row is None:
        raise NotFound("Validation run not found.", code="VALIDATION_NOT_FOUND")
    return row


def resolve_connection(ctx: TenantCtx, project: Project, connection_id: uuid.UUID | None) -> SfConnection:
    conn = ctx.session.execute(
        select(SfConnection).where(SfConnection.id == (connection_id or project.connection_id))
    ).scalar_one_or_none()
    if conn is None or conn.client_id != project.client_id:
        raise NotFound(
            "Salesforce connection not found for this project's client.", code="CONNECTION_NOT_FOUND"
        )
    if conn.status != ConnectionStatus.CONNECTED.value:
        raise PreconditionFailed(
            "The Salesforce connection must be connected.", code="CONNECTION_NOT_CONNECTED"
        )
    return conn


@router.post(
    "/packages/{package_id}/validations",
    response_model=ValidationRunOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_validation(
    package_id: uuid.UUID, body: ValidateRequest, ctx: TenantCtx, idem: IdempotencyKey
) -> ValidationRunOut:
    ctx.require(Permission.GENERATE_RUN)
    pkg: Package = get_package(ctx, package_id)
    project = project_service.get_project(ctx, pkg.project_id)
    conn: SfConnection | None = None
    if body.kind != "static":
        if pkg.status == "superseded":
            raise PreconditionFailed("This package was superseded by a newer one.", code="PACKAGE_SUPERSEDED")
        conn = resolve_connection(ctx, project, body.connection_id)
        if body.kind == "cli_agent_validate" and conn.org_type == OrgType.PRODUCTION.value:
            raise PreconditionFailed(
                "Agent validation does not run against production; use a check-only deploy validation.",
                code="NOT_ALLOWED_IN_PRODUCTION",
            )
        if conn.org_type == OrgType.PRODUCTION.value:
            if not ctx.org.production_deployments_enabled:
                raise PreconditionFailed(
                    "Production deployments are disabled by policy.", code="PRODUCTION_DISABLED_BY_POLICY"
                )
            if not conn.deploy_enabled:
                raise PreconditionFailed(
                    "Deployments are not enabled on this production connection.",
                    code="PRODUCTION_CONNECTION_NOT_ENABLED",
                )
    run = ValidationRun(
        organization_id=ctx.org_id,
        project_id=project.id,
        package_id=pkg.id,
        package_checksum=pkg.checksum,
        connection_id=conn.id if conn else None,
        sf_org_id=conn.sf_org_id if conn else None,
        kind=body.kind,
        status="queued",
        results={},
        validator_version="static-1" if body.kind == "static" else "cli-1",
        created_by=ctx.user.id,
    )
    ctx.session.add(run)
    ctx.session.flush()
    job_type = JobType.VALIDATE_STATIC if body.kind == "static" else JobType.VALIDATE_CLI
    job, created = jobs.enqueue(
        ctx.session,
        org_id=ctx.org_id,
        job_type=job_type,
        created_by=ctx.user.id,
        idempotency_key=idem,
        payload={"validation_run_id": str(run.id)},
    )
    if not created:
        ctx.session.delete(run)
        ctx.session.flush()
        run = ctx.session.execute(
            select(ValidationRun).where(ValidationRun.id == uuid.UUID(job.payload["validation_run_id"]))
        ).scalar_one()
    else:
        audit.record_ctx(
            ctx,
            "validation.requested",
            "package",
            pkg.id,
            {
                "kind": body.kind,
                "run_id": str(run.id),
                "checksum": pkg.checksum,
                "connection_id": str(conn.id) if conn else None,
            },
        )
    return ValidationRunOut.model_validate(run).model_copy(update={"job_id": job.id})


@router.get("/packages/{package_id}/validations", response_model=list[ValidationRunOut])
def list_validations(package_id: uuid.UUID, ctx: TenantCtx) -> list[ValidationRun]:
    ctx.require(Permission.READ)
    get_package(ctx, package_id)
    return list(
        ctx.session.execute(
            select(ValidationRun)
            .where(ValidationRun.package_id == package_id)
            .order_by(ValidationRun.created_at.desc())
        ).scalars()
    )


@router.get("/validations/{run_id}", response_model=ValidationRunOut)
def get_validation(run_id: uuid.UUID, ctx: TenantCtx) -> ValidationRun:
    ctx.require(Permission.READ)
    return get_run(ctx, run_id)

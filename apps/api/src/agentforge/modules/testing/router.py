from __future__ import annotations

import uuid

from fastapi import APIRouter, status
from sqlalchemy import func, select

from agentforge.core.deps import IdempotencyKey, TenantCtx
from agentforge.core.errors import NotFound, PreconditionFailed
from agentforge.db.models import AgentSpecRow, Deployment, Package, TestCase, TestRun, ValidationRun
from agentforge.domain.enums import JobType, OrgType, SpecStatus
from agentforge.domain.permissions import Permission
from agentforge.modules.audit import service as audit
from agentforge.modules.design.service import get_spec
from agentforge.modules.generation.router import get_package
from agentforge.modules.jobs import service as jobs
from agentforge.modules.jobs.router import JobOut, job_out
from agentforge.modules.projects import service as project_service
from agentforge.modules.testing.schemas import TestCaseOut, TestRunOut, TestRunRequest
from agentforge.modules.validation.router import resolve_connection

router = APIRouter(tags=["testing"])


@router.post("/specs/{spec_id}/tests/generate", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def generate_tests(spec_id: uuid.UUID, ctx: TenantCtx, idem: IdempotencyKey) -> JobOut:
    ctx.require(Permission.GENERATE_RUN)
    spec = get_spec(ctx, spec_id)
    if spec.status != SpecStatus.APPROVED.value:
        raise PreconditionFailed("Tests are generated from an approved spec.", code="SPEC_NOT_APPROVED")
    job, created = jobs.enqueue(
        ctx.session,
        org_id=ctx.org_id,
        job_type=JobType.GENERATE_TESTS,
        created_by=ctx.user.id,
        idempotency_key=idem,
        payload={"spec_id": str(spec.id)},
    )
    if created:
        audit.record_ctx(ctx, "tests.generation_requested", "agent_spec", spec.id, {"job_id": str(job.id)})
    return job_out(job)


@router.get("/specs/{spec_id}/tests", response_model=list[TestCaseOut])
def list_cases(spec_id: uuid.UUID, ctx: TenantCtx) -> list[TestCase]:
    ctx.require(Permission.READ)
    get_spec(ctx, spec_id)
    latest = ctx.session.execute(
        select(func.max(TestCase.version)).where(TestCase.spec_id == spec_id)
    ).scalar_one()
    if latest is None:
        return []
    return list(
        ctx.session.execute(
            select(TestCase)
            .where(TestCase.spec_id == spec_id, TestCase.version == latest)
            .order_by(TestCase.test_name)
        ).scalars()
    )


@router.post(
    "/packages/{package_id}/test-runs", response_model=TestRunOut, status_code=status.HTTP_202_ACCEPTED
)
def start_test_run(
    package_id: uuid.UUID, body: TestRunRequest, ctx: TenantCtx, idem: IdempotencyKey
) -> TestRunOut:
    ctx.require(Permission.GENERATE_RUN)
    pkg: Package = get_package(ctx, package_id)
    project = project_service.get_project(ctx, pkg.project_id)
    conn = resolve_connection(ctx, project, body.connection_id)
    if conn.org_type == OrgType.PRODUCTION.value:
        raise PreconditionFailed(
            "Agent tests can change data and never run in production.", code="NOT_ALLOWED_IN_PRODUCTION"
        )
    if pkg.status == "superseded":
        raise PreconditionFailed("This package was superseded by a newer one.", code="PACKAGE_SUPERSEDED")
    if (
        ctx.session.execute(
            select(ValidationRun.id).where(
                ValidationRun.package_id == pkg.id,
                ValidationRun.kind == "static",
                ValidationRun.status == "passed",
            )
        ).first()
        is None
    ):
        raise PreconditionFailed("Run static validation on this package first.", code="PACKAGE_NOT_VALIDATED")
    has_cases = ctx.session.execute(
        select(func.count()).select_from(TestCase).where(TestCase.spec_id == pkg.spec_id)
    ).scalar_one()
    if not has_cases:
        raise PreconditionFailed("Generate test cases for this package's spec first.", code="NO_TEST_CASES")
    deployed = ctx.session.execute(
        select(Deployment.id).where(
            Deployment.package_checksum == pkg.checksum,
            Deployment.connection_id == conn.id,
            Deployment.status == "succeeded",
        )
    ).first()
    if deployed is None:
        raise PreconditionFailed(
            "Deploy this exact package to the test org before running its agent tests.",
            code="PACKAGE_NOT_DEPLOYED_TO_TEST_ORG",
        )
    run = TestRun(
        organization_id=ctx.org_id,
        project_id=project.id,
        package_id=pkg.id,
        package_checksum=pkg.checksum,
        connection_id=conn.id,
        org_type=conn.org_type,
        status="queued",
        results={},
        created_by=ctx.user.id,
    )
    ctx.session.add(run)
    ctx.session.flush()
    job, created = jobs.enqueue(
        ctx.session,
        org_id=ctx.org_id,
        job_type=JobType.RUN_TESTS,
        created_by=ctx.user.id,
        idempotency_key=idem,
        payload={"test_run_id": str(run.id)},
    )
    if not created:
        ctx.session.delete(run)
        ctx.session.flush()
        run = ctx.session.execute(
            select(TestRun).where(TestRun.id == uuid.UUID(job.payload["test_run_id"]))
        ).scalar_one()
    else:
        audit.record_ctx(
            ctx,
            "tests.run_requested",
            "package",
            pkg.id,
            {"run_id": str(run.id), "checksum": pkg.checksum, "connection_id": str(conn.id)},
        )
    return TestRunOut.model_validate(run).model_copy(update={"job_id": job.id})


@router.get("/packages/{package_id}/test-runs", response_model=list[TestRunOut])
def list_test_runs(package_id: uuid.UUID, ctx: TenantCtx) -> list[TestRun]:
    ctx.require(Permission.READ)
    get_package(ctx, package_id)
    return list(
        ctx.session.execute(
            select(TestRun).where(TestRun.package_id == package_id).order_by(TestRun.created_at.desc())
        ).scalars()
    )


@router.get("/test-runs/{run_id}", response_model=TestRunOut)
def get_test_run(run_id: uuid.UUID, ctx: TenantCtx) -> TestRun:
    ctx.require(Permission.READ)
    row = ctx.session.execute(select(TestRun).where(TestRun.id == run_id)).scalar_one_or_none()
    if row is None:
        raise NotFound("Test run not found.", code="TEST_RUN_NOT_FOUND")
    return row


_ = AgentSpecRow

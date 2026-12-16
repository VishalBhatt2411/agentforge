from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from agentforge.core.deps import IdempotencyKey, TenantCtx
from agentforge.core.errors import Conflict, NotFound, PreconditionFailed
from agentforge.db.models import AgentSpecRow, Requirement
from agentforge.domain.enums import JobType
from agentforge.domain.permissions import Permission
from agentforge.modules.audit import service as audit
from agentforge.modules.design import service
from agentforge.modules.design.schemas import (
    GenerateSpecRequest,
    ReviewComment,
    SpecOut,
    SpecSummary,
    SpecUpdate,
)
from agentforge.modules.jobs import service as jobs
from agentforge.modules.jobs.router import JobOut, job_out
from agentforge.modules.projects import service as project_service

router = APIRouter(tags=["design"])


@router.post(
    "/projects/{project_id}/specs/generate", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED
)
def generate_spec(
    project_id: uuid.UUID, body: GenerateSpecRequest, ctx: TenantCtx, idem: IdempotencyKey
) -> JobOut:
    ctx.require(Permission.GENERATE_RUN)
    project = project_service.get_project(ctx, project_id)
    req = project_service.get_requirement(ctx, body.requirement_id)
    if req.project_id != project.id:
        raise NotFound("Requirement not found.", code="REQUIREMENT_NOT_FOUND")
    doc = _analysis_doc(req)
    if doc is None:
        raise PreconditionFailed(
            "Analyze the requirement before designing the agent.", code="REQUIREMENT_NOT_ANALYZED"
        )
    if any(a.get("blocking") for a in doc.get("ambiguities", [])):
        raise Conflict(
            "The requirement has blocking ambiguities. Resolve them in the analysis first.",
            code="BLOCKING_AMBIGUITY",
            details={"questions": [a["question"] for a in doc["ambiguities"] if a.get("blocking")]},
        )
    snapshot_id = body.snapshot_id or service.latest_snapshot_id(ctx.session, project.connection_id)
    if body.snapshot_id and service.load_snapshot(ctx.session, body.snapshot_id) is None:
        raise NotFound("Inventory snapshot not found.", code="INVENTORY_NOT_FOUND")
    job, created = jobs.enqueue(
        ctx.session,
        org_id=ctx.org_id,
        job_type=JobType.GENERATE_SPEC,
        created_by=ctx.user.id,
        idempotency_key=idem,
        payload={
            "project_id": str(project.id),
            "requirement_id": str(req.id),
            "snapshot_id": str(snapshot_id) if snapshot_id else None,
        },
    )
    if created:
        audit.record_ctx(
            ctx,
            "spec.generation_requested",
            "project",
            project.id,
            {"job_id": str(job.id), "requirement_id": str(req.id)},
        )
    return job_out(job)


def _analysis_doc(req: Requirement) -> dict | None:  # type: ignore[type-arg]
    a = req.analysis
    return a.get("document") if isinstance(a, dict) and req.status == "analyzed" else None


@router.get("/projects/{project_id}/specs", response_model=list[SpecSummary])
def list_specs(project_id: uuid.UUID, ctx: TenantCtx) -> list[SpecSummary]:
    ctx.require(Permission.READ)
    project_service.get_project(ctx, project_id)
    from sqlalchemy import select

    rows = ctx.session.execute(
        select(AgentSpecRow)
        .where(AgentSpecRow.project_id == project_id)
        .order_by(AgentSpecRow.version.desc())
    ).scalars()
    return [service.to_summary(ctx.session, r) for r in rows]


@router.get("/specs/{spec_id}", response_model=SpecOut)
def get_spec(spec_id: uuid.UUID, ctx: TenantCtx) -> SpecOut:
    ctx.require(Permission.READ)
    return service.to_out(ctx.session, service.get_spec(ctx, spec_id))


@router.put("/specs/{spec_id}", response_model=SpecOut)
def update_spec(spec_id: uuid.UUID, body: SpecUpdate, ctx: TenantCtx) -> SpecOut:
    row = service.get_spec(ctx, spec_id)
    project = project_service.get_project(ctx, row.project_id)
    return service.to_out(
        ctx.session, service.update_spec(ctx, row, project, body.spec, body.expected_row_version)
    )


@router.post("/specs/{spec_id}/revisions", response_model=SpecOut, status_code=status.HTTP_201_CREATED)
def create_revision(spec_id: uuid.UUID, ctx: TenantCtx) -> SpecOut:
    return service.to_out(ctx.session, service.revise(ctx, service.get_spec(ctx, spec_id)))


@router.post("/specs/{spec_id}/submit", response_model=SpecOut)
def submit_spec(spec_id: uuid.UUID, ctx: TenantCtx) -> SpecOut:
    return service.to_out(ctx.session, service.submit(ctx, service.get_spec(ctx, spec_id)))


@router.post("/specs/{spec_id}/request-changes", response_model=SpecOut)
def request_changes(spec_id: uuid.UUID, body: ReviewComment, ctx: TenantCtx) -> SpecOut:
    return service.to_out(
        ctx.session, service.request_changes(ctx, service.get_spec(ctx, spec_id), body.comment)
    )


@router.post("/specs/{spec_id}/approve", response_model=SpecOut)
def approve_spec(spec_id: uuid.UUID, ctx: TenantCtx) -> SpecOut:
    row = service.get_spec(ctx, spec_id)
    return service.to_out(
        ctx.session, service.approve(ctx, row, project_service.get_project(ctx, row.project_id))
    )

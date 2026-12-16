from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, File, Query, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import select

from agentforge.core.deps import IdempotencyKey, Paging, TenantCtx
from agentforge.core.errors import Conflict, ValidationFailed
from agentforge.core.pagination import Page, paginate
from agentforge.db.models import Project, Requirement
from agentforge.domain.enums import JobType, ProjectStatus
from agentforge.domain.permissions import Permission
from agentforge.domain.spec import RequirementDoc
from agentforge.modules.audit import service as audit
from agentforge.modules.jobs import service as jobs
from agentforge.modules.jobs.router import JobOut, job_out
from agentforge.modules.projects import service
from agentforge.modules.projects.documents import MAX_UPLOAD_BYTES, extract_text
from agentforge.modules.projects.schemas import (
    ProjectCreate,
    ProjectOut,
    ProjectUpdate,
    RequirementCreate,
    RequirementOut,
    RequirementSummary,
)

router = APIRouter(tags=["projects"])


@router.post("/projects", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(body: ProjectCreate, ctx: TenantCtx) -> Project:
    return service.create_project(ctx, body)


@router.get("/projects", response_model=Page[ProjectOut])
def list_projects(
    ctx: TenantCtx,
    paging: Paging,
    client_id: Annotated[uuid.UUID | None, Query()] = None,
    status_: Annotated[ProjectStatus | None, Query(alias="status")] = None,
) -> Page[ProjectOut]:
    ctx.require(Permission.READ)
    stmt = select(Project)
    if client_id:
        stmt = stmt.where(Project.client_id == client_id)
    if status_:
        stmt = stmt.where(Project.status == status_.value)
    rows, nxt = paginate(ctx.session, stmt, Project, **paging)
    return Page[ProjectOut](items=[ProjectOut.model_validate(r) for r in rows], next_cursor=nxt)


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: uuid.UUID, ctx: TenantCtx) -> Project:
    ctx.require(Permission.READ)
    return service.get_project(ctx, project_id)


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(project_id: uuid.UUID, body: ProjectUpdate, ctx: TenantCtx) -> Project:
    return service.update_project(ctx, service.get_project(ctx, project_id), body)


# ───────────── requirements ─────────────


@router.post(
    "/projects/{project_id}/requirements", response_model=RequirementOut, status_code=status.HTTP_201_CREATED
)
def add_requirement(project_id: uuid.UUID, body: RequirementCreate, ctx: TenantCtx) -> Requirement:
    return service.add_requirement(
        ctx, service.get_project(ctx, project_id), body.content, source="text", filename=None
    )


@router.post(
    "/projects/{project_id}/requirements/upload",
    response_model=RequirementOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_requirement(
    project_id: uuid.UUID, ctx: TenantCtx, file: Annotated[UploadFile, File()]
) -> Requirement:
    ctx.require(Permission.PROJECTS_WRITE)
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    name = (file.filename or "document")[:255]
    text = extract_text(name, data)
    return service.add_requirement(
        ctx, service.get_project(ctx, project_id), text, source="upload", filename=name
    )


@router.get("/projects/{project_id}/requirements", response_model=list[RequirementSummary])
def list_requirements(project_id: uuid.UUID, ctx: TenantCtx) -> list[RequirementSummary]:
    ctx.require(Permission.READ)
    service.get_project(ctx, project_id)
    rows = ctx.session.execute(
        select(Requirement).where(Requirement.project_id == project_id).order_by(Requirement.version.desc())
    ).scalars()
    return [service.summarize(r) for r in rows]


@router.get("/requirements/{requirement_id}", response_model=RequirementOut)
def get_requirement(requirement_id: uuid.UUID, ctx: TenantCtx) -> Requirement:
    ctx.require(Permission.READ)
    return service.get_requirement(ctx, requirement_id)


@router.post(
    "/requirements/{requirement_id}/analyze", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED
)
def analyze_requirement(
    requirement_id: uuid.UUID, ctx: TenantCtx, idem: IdempotencyKey, force: bool = False
) -> JobOut:
    ctx.require(Permission.GENERATE_RUN)
    req = service.get_requirement(ctx, requirement_id)
    if service.analysis_is_edited(req) and not force:
        raise Conflict(
            "This analysis has human edits; re-running would replace them. Pass force=true to confirm.",
            code="ANALYSIS_HAS_EDITS",
        )
    job, created = jobs.enqueue(
        ctx.session,
        org_id=ctx.org_id,
        job_type=JobType.ANALYZE_REQUIREMENT,
        created_by=ctx.user.id,
        idempotency_key=idem,
        payload={"requirement_id": str(req.id)},
    )
    if created:
        audit.record_ctx(
            ctx, "requirement.analysis_requested", "requirement", req.id, {"job_id": str(job.id)}
        )
    return job_out(job)


@router.put("/requirements/{requirement_id}/analysis", response_model=RequirementOut)
def edit_analysis(requirement_id: uuid.UUID, body: dict[str, Any], ctx: TenantCtx) -> Requirement:
    """A human reviewer's corrected requirement. Re-validated against the same schema the AI output must satisfy."""
    ctx.require(Permission.SPECS_EDIT)
    req = service.get_requirement(ctx, requirement_id)
    try:
        doc = RequirementDoc.model_validate(body)
    except ValidationError as exc:
        raise ValidationFailed(
            "The requirement analysis is invalid.",
            code="ANALYSIS_INVALID",
            details={"errors": [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()[:20]]},
        ) from exc
    prev: dict[str, Any] = req.analysis if isinstance(req.analysis, dict) else {}
    req.analysis = {
        **prev,
        "document": doc.model_dump(mode="json"),
        "edited": True,
        "edited_by": str(ctx.user.id),
        "edited_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    req.status = "analyzed"
    project = service.get_project(ctx, req.project_id)
    if project.status == ProjectStatus.DRAFT.value:
        service.advance_project(project, ProjectStatus.IN_DESIGN)
    audit.record_ctx(
        ctx,
        "requirement.analysis_edited",
        "requirement",
        req.id,
        {"blocking_ambiguity": doc.has_blocking_ambiguity},
    )
    return req

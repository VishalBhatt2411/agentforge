from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from agentforge.core.deps import Ctx
from agentforge.core.errors import Conflict, NotFound, PreconditionFailed
from agentforge.db.models import Client, Project, Requirement, SfConnection
from agentforge.domain.enums import ConnectionStatus, ProjectStatus
from agentforge.domain.permissions import Permission
from agentforge.domain.states import project_advance_forward, project_transition
from agentforge.modules.audit import service as audit
from agentforge.modules.projects.documents import normalize_text
from agentforge.modules.projects.schemas import ProjectCreate, ProjectUpdate, RequirementSummary


def get_project(ctx: Ctx, project_id: uuid.UUID) -> Project:
    row = ctx.session.execute(select(Project).where(Project.id == project_id)).scalar_one_or_none()
    if row is None:
        raise NotFound("Project not found.", code="PROJECT_NOT_FOUND")
    return row


def get_requirement(ctx: Ctx, requirement_id: uuid.UUID) -> Requirement:
    row = ctx.session.execute(
        select(Requirement).where(Requirement.id == requirement_id)
    ).scalar_one_or_none()
    if row is None:
        raise NotFound("Requirement not found.", code="REQUIREMENT_NOT_FOUND")
    return row


def create_project(ctx: Ctx, body: ProjectCreate) -> Project:
    ctx.require(Permission.PROJECTS_WRITE)
    if ctx.session.execute(select(Client.id).where(Client.id == body.client_id)).scalar_one_or_none() is None:
        raise NotFound("Client not found.", code="CLIENT_NOT_FOUND")
    conn = ctx.session.execute(
        select(SfConnection).where(SfConnection.id == body.connection_id)
    ).scalar_one_or_none()
    if conn is None or conn.client_id != body.client_id:
        raise NotFound("Salesforce connection not found for this client.", code="CONNECTION_NOT_FOUND")
    if conn.status != ConnectionStatus.CONNECTED.value:
        raise PreconditionFailed(
            "The Salesforce connection must be connected.", code="CONNECTION_NOT_CONNECTED"
        )
    project = Project(
        organization_id=ctx.org_id,
        client_id=body.client_id,
        connection_id=conn.id,
        name=body.name,
        description=body.description,
        target_api_version=conn.api_version or "68.0",
        created_by=ctx.user.id,
    )
    ctx.session.add(project)
    try:
        ctx.session.flush()
    except IntegrityError as exc:
        raise Conflict("Could not create the project.", code="PROJECT_CONFLICT") from exc
    audit.record_ctx(
        ctx,
        "project.created",
        "project",
        project.id,
        {"name": project.name, "connection_id": str(conn.id), "org_type": conn.org_type},
    )
    return project


def update_project(ctx: Ctx, project: Project, body: ProjectUpdate) -> Project:
    ctx.require(Permission.PROJECTS_WRITE)
    if project.version != body.expected_version:
        raise Conflict(
            "The project was changed by someone else. Reload and retry.",
            code="STALE_VERSION",
            details={"current_version": project.version},
        )
    changes = body.model_dump(exclude_none=True, exclude={"expected_version"})
    for k, v in changes.items():
        setattr(project, k, v)
    project.version += 1
    project.updated_at = datetime.now(UTC)
    ctx.session.flush()
    audit.record_ctx(ctx, "project.updated", "project", project.id, changes)
    return project


def advance_project(project: Project, target: ProjectStatus) -> None:
    project.status = project_transition(ProjectStatus(project.status), target).value
    project.updated_at = datetime.now(UTC)


def advance_project_forward(project: Project, target: ProjectStatus) -> None:
    """Best-effort, forward-only progress marker (never raises, never moves a project backwards)."""
    new = project_advance_forward(ProjectStatus(project.status), target)
    if new.value != project.status:
        project.status = new.value
        project.updated_at = datetime.now(UTC)


def add_requirement(
    ctx: Ctx, project: Project, content: str, *, source: str, filename: str | None
) -> Requirement:
    ctx.require(Permission.PROJECTS_WRITE)
    text = normalize_text(content)
    digest = hashlib.sha256(text.encode()).hexdigest()
    next_version = (
        ctx.session.execute(
            select(func.coalesce(func.max(Requirement.version), 0)).where(
                Requirement.project_id == project.id
            )
        ).scalar_one()
        + 1
    )
    req = Requirement(
        organization_id=ctx.org_id,
        project_id=project.id,
        version=next_version,
        content=text,
        source=source,
        filename=filename,
        content_sha256=digest,
        created_by=ctx.user.id,
    )
    ctx.session.add(req)
    try:
        ctx.session.flush()
    except IntegrityError as exc:
        raise Conflict(
            "Another requirement version was added at the same time. Retry.", code="VERSION_CONFLICT"
        ) from exc
    audit.record_ctx(
        ctx,
        "requirement.created",
        "requirement",
        req.id,
        {"project_id": str(project.id), "version": next_version, "source": source, "sha256": digest},
    )
    return req


def summarize(req: Requirement) -> RequirementSummary:
    return RequirementSummary(
        id=req.id,
        project_id=req.project_id,
        version=req.version,
        source=req.source,
        filename=req.filename,
        status=req.status,
        preview=req.content[:240],
        created_at=req.created_at,
    )


def analysis_is_edited(req: Requirement) -> bool:
    a: Any = req.analysis
    return bool(isinstance(a, dict) and a.get("edited"))

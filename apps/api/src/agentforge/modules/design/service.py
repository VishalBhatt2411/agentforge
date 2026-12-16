from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agentforge.core.deps import Ctx
from agentforge.core.errors import Conflict, NotFound, PreconditionFailed, ValidationFailed
from agentforge.db.models import AgentSpecRow, OrgInventorySnapshot, Project
from agentforge.domain import rules
from agentforge.domain.enums import ProjectStatus, SpecStatus
from agentforge.domain.permissions import Permission
from agentforge.domain.spec import SCHEMA_VERSION, AgentSpec
from agentforge.domain.states import spec_transition
from agentforge.modules.audit import service as audit
from agentforge.modules.design.schemas import Finding, SpecOut, SpecSummary
from agentforge.modules.projects.service import advance_project


def get_spec(ctx: Ctx, spec_id: uuid.UUID) -> AgentSpecRow:
    row = ctx.session.execute(select(AgentSpecRow).where(AgentSpecRow.id == spec_id)).scalar_one_or_none()
    if row is None:
        raise NotFound("Agent spec not found.", code="SPEC_NOT_FOUND")
    return row


def snapshot_dict(snap: OrgInventorySnapshot | None) -> dict[str, Any] | None:
    if snap is None:
        return None
    return {
        "status": snap.status,
        "objects": snap.objects,
        "flows": snap.flows,
        "apex_actions": snap.apex_actions,
        "agentforce": snap.agentforce,
    }


def load_snapshot(ctx_session: Session, snapshot_id: uuid.UUID | None) -> OrgInventorySnapshot | None:
    if snapshot_id is None:
        return None
    return ctx_session.execute(
        select(OrgInventorySnapshot).where(OrgInventorySnapshot.id == snapshot_id)
    ).scalar_one_or_none()


def latest_snapshot_id(session: Session, connection_id: uuid.UUID) -> uuid.UUID | None:
    return session.execute(
        select(OrgInventorySnapshot.id)
        .where(
            OrgInventorySnapshot.connection_id == connection_id,
            OrgInventorySnapshot.status.in_(("complete", "partial")),
        )
        .order_by(OrgInventorySnapshot.started_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def evaluate_row(session: Session, row: AgentSpecRow) -> list[rules.Finding]:
    spec = AgentSpec.model_validate(row.spec_json)
    facts = rules.InventoryFacts.from_snapshot(snapshot_dict(load_snapshot(session, row.snapshot_id)))
    return rules.evaluate(spec, facts)


def to_out(session: Session, row: AgentSpecRow) -> SpecOut:
    findings = evaluate_row(session, row)
    return SpecOut(
        id=row.id,
        project_id=row.project_id,
        version=row.version,
        status=SpecStatus(row.status),
        row_version=row.row_version,
        requirement_id=row.requirement_id,
        snapshot_id=row.snapshot_id,
        schema_version=row.schema_version,
        spec=row.spec_json,
        findings=[Finding(**f.as_dict()) for f in findings],
        approvable=not rules.blocking(findings)
        and row.status in (SpecStatus.DRAFT.value, SpecStatus.IN_REVIEW.value),
        approved_by=row.approved_by,
        approved_at=row.approved_at,
        created_by=row.created_by,
        created_at=row.created_at,
    )


def to_summary(session: Session, row: AgentSpecRow) -> SpecSummary:
    findings = evaluate_row(session, row)
    return SpecSummary(
        id=row.id,
        project_id=row.project_id,
        version=row.version,
        status=SpecStatus(row.status),
        requirement_id=row.requirement_id,
        snapshot_id=row.snapshot_id,
        approved_by=row.approved_by,
        approved_at=row.approved_at,
        created_at=row.created_at,
        error_count=sum(f.severity is rules.Severity.ERROR for f in findings),
        warning_count=sum(f.severity is rules.Severity.WARNING for f in findings),
    )


def next_version(session: Session, project_id: uuid.UUID) -> int:
    return (
        int(
            session.execute(
                select(func.coalesce(func.max(AgentSpecRow.version), 0)).where(
                    AgentSpecRow.project_id == project_id
                )
            ).scalar_one()
        )
        + 1
    )


def parse_spec(body: dict[str, Any], project: Project) -> AgentSpec:
    try:
        spec = AgentSpec.model_validate(body)
    except ValidationError as exc:
        raise ValidationFailed(
            "The agent spec is invalid.",
            code="SPEC_INVALID",
            details={
                "errors": [{"loc": [str(x) for x in e["loc"]], "msg": e["msg"]} for e in exc.errors()[:25]]
            },
        ) from exc
    # The target API version is a fact about the org, not a design choice: it cannot be edited away from the project's.
    if spec.agent.target_api_version != project.target_api_version:
        spec.agent.target_api_version = project.target_api_version
    return spec


def update_spec(
    ctx: Ctx, row: AgentSpecRow, project: Project, body: dict[str, Any], expected_row_version: int
) -> AgentSpecRow:
    ctx.require(Permission.SPECS_EDIT)
    if row.status not in (SpecStatus.DRAFT.value, SpecStatus.IN_REVIEW.value):
        raise Conflict(
            "Only draft or in-review specs can be edited. Create a revision instead.",
            code="SPEC_NOT_EDITABLE",
        )
    if row.row_version != expected_row_version:
        raise Conflict(
            "The spec was changed by someone else. Reload and retry.",
            code="STALE_VERSION",
            details={"current_row_version": row.row_version},
        )
    spec = parse_spec(body, project)
    row.spec_json = spec.model_dump(mode="json")
    row.row_version += 1
    if row.status == SpecStatus.IN_REVIEW.value:
        row.status = spec_transition(SpecStatus.IN_REVIEW, SpecStatus.DRAFT).value  # an edit withdraws review
    ctx.session.flush()
    audit.record_ctx(
        ctx, "spec.edited", "agent_spec", row.id, {"version": row.version, "row_version": row.row_version}
    )
    return row


def revise(ctx: Ctx, row: AgentSpecRow) -> AgentSpecRow:
    ctx.require(Permission.SPECS_EDIT)
    new = AgentSpecRow(
        organization_id=ctx.org_id,
        project_id=row.project_id,
        requirement_id=row.requirement_id,
        snapshot_id=row.snapshot_id,
        version=next_version(ctx.session, row.project_id),
        schema_version=SCHEMA_VERSION,
        spec_json=row.spec_json,
        status=SpecStatus.DRAFT.value,
        created_by=ctx.user.id,
    )
    ctx.session.add(new)
    try:
        ctx.session.flush()
    except IntegrityError as exc:
        raise Conflict(
            "Another revision was created at the same time. Retry.", code="VERSION_CONFLICT"
        ) from exc
    audit.record_ctx(
        ctx,
        "spec.revision_created",
        "agent_spec",
        new.id,
        {"from_version": row.version, "version": new.version},
    )
    return new


def submit(ctx: Ctx, row: AgentSpecRow) -> AgentSpecRow:
    ctx.require(Permission.SPECS_EDIT)
    row.status = spec_transition(SpecStatus(row.status), SpecStatus.IN_REVIEW).value
    audit.record_ctx(ctx, "spec.submitted", "agent_spec", row.id, {"version": row.version})
    return row


def request_changes(ctx: Ctx, row: AgentSpecRow, comment: str) -> AgentSpecRow:
    ctx.require(Permission.SPECS_APPROVE)
    if row.status != SpecStatus.IN_REVIEW.value:
        raise Conflict("Only specs in review can be sent back.", code="SPEC_NOT_IN_REVIEW")
    row.status = spec_transition(SpecStatus.IN_REVIEW, SpecStatus.DRAFT).value
    audit.record_ctx(
        ctx, "spec.changes_requested", "agent_spec", row.id, {"version": row.version, "comment": comment}
    )
    return row


def approve(ctx: Ctx, row: AgentSpecRow, project: Project) -> AgentSpecRow:
    ctx.require(Permission.SPECS_APPROVE)
    if row.status not in (SpecStatus.DRAFT.value, SpecStatus.IN_REVIEW.value):
        raise Conflict("This spec cannot be approved in its current state.", code="SPEC_NOT_APPROVABLE")
    findings = evaluate_row(ctx.session, row)
    errors = rules.blocking(findings)
    if errors:
        raise PreconditionFailed(
            "The spec has blocking issues and cannot be approved.",
            code="SPEC_HAS_BLOCKERS",
            details={"findings": [f.as_dict() for f in errors]},
        )
    now = datetime.now(UTC)
    for other in ctx.session.execute(
        select(AgentSpecRow).where(
            AgentSpecRow.project_id == row.project_id, AgentSpecRow.status == SpecStatus.APPROVED.value
        )
    ).scalars():
        other.status = spec_transition(SpecStatus.APPROVED, SpecStatus.SUPERSEDED).value
    row.status, row.approved_by, row.approved_at = SpecStatus.APPROVED.value, ctx.user.id, now
    advance_project(project, ProjectStatus.DESIGN_APPROVED)
    ctx.session.flush()
    audit.record_ctx(
        ctx,
        "spec.approved",
        "agent_spec",
        row.id,
        {
            "version": row.version,
            "warnings": sum(f.severity is rules.Severity.WARNING for f in findings),
            "snapshot_id": str(row.snapshot_id) if row.snapshot_id else None,
        },
    )
    return row

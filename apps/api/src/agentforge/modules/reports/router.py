"""Read-only roll-ups for the dashboard (RLS scopes every query to the caller's tenant)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from agentforge.core.deps import TenantCtx
from agentforge.db.models import AuditEvent, Client, Deployment, Job, Project, SfConnection
from agentforge.domain.permissions import Permission, has_permission

router = APIRouter(tags=["reports"])


class ActivityItem(BaseModel):
    id: str
    event_type: str
    target_type: str | None
    target_id: str | None
    created_at: datetime


class DeploymentCard(BaseModel):
    id: str
    project_id: str
    status: str
    org_type: str
    package_checksum: str
    created_at: datetime
    submitted_at: datetime | None


class Dashboard(BaseModel):
    clients: int
    connections: int
    projects_by_status: dict[str, int]
    deployments_by_status: dict[str, int]
    jobs_active: int
    jobs_failed_24h: int
    awaiting_my_approval: list[DeploymentCard]  # empty unless the caller may approve
    recent_deployments: list[DeploymentCard]
    recent_activity: list[ActivityItem]  # empty unless the caller may read the audit log
    production_deployments_enabled: bool


def _by_status(ctx: TenantCtx, model: Any) -> dict[str, int]:
    rows = ctx.session.execute(select(model.status, func.count()).group_by(model.status)).all()
    return {str(s): int(n) for s, n in rows}


def _card(d: Deployment) -> DeploymentCard:
    return DeploymentCard(
        id=str(d.id),
        project_id=str(d.project_id),
        status=d.status,
        org_type=d.org_type,
        package_checksum=d.package_checksum,
        created_at=d.created_at,
        submitted_at=d.submitted_at,
    )


@router.get("/dashboard", response_model=Dashboard)
def dashboard(ctx: TenantCtx) -> Dashboard:
    ctx.require(Permission.READ)
    s = ctx.session
    can_approve = has_permission(ctx.role, Permission.DEPLOYMENTS_APPROVE)
    pending = (
        list(
            s.execute(
                select(Deployment)
                .where(Deployment.status == "pending_approval")
                .order_by(Deployment.submitted_at)
                .limit(10)
            ).scalars()
        )
        if can_approve
        else []
    )
    recent = list(s.execute(select(Deployment).order_by(Deployment.created_at.desc()).limit(8)).scalars())
    activity: list[ActivityItem] = []
    if has_permission(ctx.role, Permission.AUDIT_READ):
        events = s.execute(select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(12)).scalars()
        activity = [
            ActivityItem(
                id=str(e.id),
                event_type=e.event_type,
                target_type=e.target_type,
                target_id=e.target_id,
                created_at=e.created_at,
            )
            for e in events
        ]
    return Dashboard(
        clients=int(s.execute(select(func.count()).select_from(Client)).scalar_one()),
        connections=int(s.execute(select(func.count()).select_from(SfConnection)).scalar_one()),
        projects_by_status=_by_status(ctx, Project),
        deployments_by_status=_by_status(ctx, Deployment),
        jobs_active=int(
            s.execute(
                select(func.count()).select_from(Job).where(Job.status.in_(("queued", "running")))
            ).scalar_one()
        ),
        jobs_failed_24h=int(
            s.execute(
                select(func.count())
                .select_from(Job)
                .where(Job.status == "failed", Job.finished_at > datetime.now(UTC) - timedelta(hours=24))
            ).scalar_one()
        ),
        awaiting_my_approval=[_card(d) for d in pending],
        recent_deployments=[_card(d) for d in recent],
        recent_activity=activity,
        production_deployments_enabled=ctx.org.production_deployments_enabled,
    )

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import select

from agentforge.core.deps import IdempotencyKey, TenantCtx
from agentforge.db.models import Deployment
from agentforge.domain.permissions import Permission
from agentforge.modules.deployments import service
from agentforge.modules.deployments.schemas import (
    ApproveBody,
    AttemptOut,
    DeploymentCreate,
    DeploymentDetail,
    DeploymentOut,
    RejectBody,
    RevokeBody,
)
from agentforge.modules.jobs.router import JobOut, job_out
from agentforge.modules.projects import service as project_service

router = APIRouter(tags=["deployments"])


@router.post(
    "/projects/{project_id}/deployments", response_model=DeploymentDetail, status_code=status.HTTP_201_CREATED
)
def create_deployment(
    project_id: uuid.UUID, body: DeploymentCreate, ctx: TenantCtx, idem: IdempotencyKey
) -> DeploymentDetail:
    return service.detail(ctx, service.create(ctx, project_id, body, idem))


@router.get("/projects/{project_id}/deployments", response_model=list[DeploymentOut])
def list_project_deployments(project_id: uuid.UUID, ctx: TenantCtx) -> list[Deployment]:
    ctx.require(Permission.READ)
    project_service.get_project(ctx, project_id)
    return list(
        ctx.session.execute(
            select(Deployment)
            .where(Deployment.project_id == project_id)
            .order_by(Deployment.created_at.desc())
        ).scalars()
    )


@router.get("/deployments", response_model=list[DeploymentOut])
def list_deployments(
    ctx: TenantCtx,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[Deployment]:
    ctx.require(Permission.READ)
    q = select(Deployment).order_by(Deployment.created_at.desc()).limit(limit)
    if status_filter:
        q = q.where(Deployment.status == status_filter)
    return list(ctx.session.execute(q).scalars())


@router.get("/deployments/{deployment_id}", response_model=DeploymentDetail)
def get_deployment(deployment_id: uuid.UUID, ctx: TenantCtx) -> DeploymentDetail:
    ctx.require(Permission.READ)
    return service.detail(ctx, service.get_deployment(ctx, deployment_id))


@router.get("/deployments/{deployment_id}/attempts", response_model=list[AttemptOut])
def list_attempts(deployment_id: uuid.UUID, ctx: TenantCtx) -> list[AttemptOut]:
    ctx.require(Permission.READ)
    service.get_deployment(ctx, deployment_id)
    return service.attempts_out(ctx, deployment_id)


@router.post("/deployments/{deployment_id}/submit", response_model=DeploymentDetail)
def submit_deployment(deployment_id: uuid.UUID, ctx: TenantCtx) -> DeploymentDetail:
    return service.detail(ctx, service.submit(ctx, deployment_id))


@router.post("/deployments/{deployment_id}/approve", response_model=DeploymentDetail)
def approve_deployment(deployment_id: uuid.UUID, body: ApproveBody, ctx: TenantCtx) -> DeploymentDetail:
    return service.detail(ctx, service.approve(ctx, deployment_id, body.comments))


@router.post("/deployments/{deployment_id}/reject", response_model=DeploymentDetail)
def reject_deployment(deployment_id: uuid.UUID, body: RejectBody, ctx: TenantCtx) -> DeploymentDetail:
    return service.detail(ctx, service.reject(ctx, deployment_id, body.comments))


@router.post("/deployments/{deployment_id}/revoke", response_model=DeploymentDetail)
def revoke_deployment(deployment_id: uuid.UUID, body: RevokeBody, ctx: TenantCtx) -> DeploymentDetail:
    return service.detail(ctx, service.revoke(ctx, deployment_id, body.reason))


@router.post(
    "/deployments/{deployment_id}/execute", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED
)
def execute_deployment(deployment_id: uuid.UUID, ctx: TenantCtx, idem: IdempotencyKey) -> JobOut:
    _, job = service.request_execution(ctx, deployment_id, idem)
    return job_out(job)


@router.post(
    "/deployments/{deployment_id}/reconcile", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED
)
def reconcile_deployment(deployment_id: uuid.UUID, ctx: TenantCtx, idem: IdempotencyKey) -> JobOut:
    _, job = service.request_reconcile(ctx, deployment_id, idem)
    return job_out(job)

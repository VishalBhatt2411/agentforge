from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import select

from agentforge.core.deps import IdempotencyKey, TenantCtx
from agentforge.db.models import SfConnection
from agentforge.domain.permissions import Permission
from agentforge.modules.clients.router import get_client_or_404
from agentforge.modules.jobs.router import JobOut, job_out
from agentforge.modules.salesforce import service
from agentforge.modules.salesforce.schemas import (
    ConnectionOut,
    ConnectionTestOut,
    ConnectionUpdate,
    ConnectStart,
    ConnectStartOut,
    DiscoverRequest,
    OAuthCallback,
    SnapshotOut,
)

router = APIRouter(tags=["salesforce"])


@router.post("/clients/{client_id}/salesforce/connect", response_model=ConnectStartOut)
def start_connect(client_id: uuid.UUID, body: ConnectStart, ctx: TenantCtx) -> ConnectStartOut:
    get_client_or_404(ctx, client_id)
    url, expires = service.start_connect(ctx, client_id, body.environment, body.label)
    return ConnectStartOut(authorize_url=url, state_expires_at=expires)


@router.post(
    "/salesforce/oauth/callback",
    response_model=ConnectionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Complete the OAuth flow (called by the web app's callback page; authenticated)",
)
def oauth_callback(body: OAuthCallback, ctx: TenantCtx) -> SfConnection:
    return service.complete_connect(ctx, body.code, body.state)


@router.get("/salesforce/connections", response_model=list[ConnectionOut])
def list_connections(
    ctx: TenantCtx, client_id: Annotated[uuid.UUID | None, Query()] = None, include_disconnected: bool = False
) -> list[SfConnection]:
    ctx.require(Permission.READ)
    stmt = select(SfConnection).order_by(SfConnection.created_at.desc())
    if client_id:
        stmt = stmt.where(SfConnection.client_id == client_id)
    if not include_disconnected:
        stmt = stmt.where(SfConnection.status != "disconnected")
    return list(ctx.session.execute(stmt).scalars())


@router.get("/salesforce/connections/{connection_id}", response_model=ConnectionOut)
def get_connection(connection_id: uuid.UUID, ctx: TenantCtx) -> SfConnection:
    ctx.require(Permission.READ)
    return service.get_connection(ctx, connection_id)


@router.patch("/salesforce/connections/{connection_id}", response_model=ConnectionOut)
def patch_connection(connection_id: uuid.UUID, body: ConnectionUpdate, ctx: TenantCtx) -> SfConnection:
    conn = service.get_connection(ctx, connection_id)
    if body.label is not None:
        ctx.require(Permission.CONNECTIONS_MANAGE)
        conn.label = body.label
    if body.deploy_enabled is not None:
        service.set_deploy_enabled(ctx, conn, body.deploy_enabled)
    return conn


@router.post("/salesforce/connections/{connection_id}/test", response_model=ConnectionTestOut)
def test_connection(connection_id: uuid.UUID, ctx: TenantCtx) -> ConnectionTestOut:
    return service.test_connection(ctx, service.get_connection(ctx, connection_id))


@router.delete("/salesforce/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(connection_id: uuid.UUID, ctx: TenantCtx) -> Response:
    service.disconnect(ctx, service.get_connection(ctx, connection_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/salesforce/connections/{connection_id}/discover",
    response_model=JobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def discover(
    connection_id: uuid.UUID, ctx: TenantCtx, idem: IdempotencyKey, body: DiscoverRequest | None = None
) -> JobOut:
    conn = service.get_connection(ctx, connection_id)
    job = service.enqueue_discovery(ctx, conn, (body or DiscoverRequest()).extra_objects, idem)
    return job_out(job)


@router.get("/salesforce/connections/{connection_id}/inventory", response_model=SnapshotOut)
def inventory(connection_id: uuid.UUID, ctx: TenantCtx) -> SnapshotOut:
    ctx.require(Permission.READ)
    service.get_connection(ctx, connection_id)
    return SnapshotOut.model_validate(service.latest_snapshot(ctx, connection_id))

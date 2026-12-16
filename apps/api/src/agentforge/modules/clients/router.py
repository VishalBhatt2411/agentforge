from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from agentforge.core.deps import Ctx, Paging, TenantCtx, requires
from agentforge.core.errors import Conflict, NotFound
from agentforge.core.pagination import Page, paginate
from agentforge.db.models import Client
from agentforge.domain.permissions import Permission
from agentforge.modules.audit import service as audit
from agentforge.modules.clients.schemas import ClientCreate, ClientOut, ClientUpdate

router = APIRouter(prefix="/clients", tags=["clients"])
Writer = Annotated[Ctx, Depends(requires(Permission.PROJECTS_WRITE))]


def get_client_or_404(ctx: Ctx, client_id: uuid.UUID) -> Client:
    row = ctx.session.execute(select(Client).where(Client.id == client_id)).scalar_one_or_none()
    if row is None:
        raise NotFound("Client not found.", code="CLIENT_NOT_FOUND")
    return row


@router.post("", response_model=ClientOut, status_code=status.HTTP_201_CREATED)
def create_client(body: ClientCreate, ctx: Writer) -> Client:
    row = Client(organization_id=ctx.org_id, name=body.name, notes=body.notes, created_by=ctx.user.id)
    ctx.session.add(row)
    try:
        ctx.session.flush()
    except IntegrityError as exc:
        raise Conflict("A client with this name already exists.", code="CLIENT_EXISTS") from exc
    audit.record_ctx(ctx, "client.created", "client", row.id, {"name": row.name})
    return row


@router.get("", response_model=Page[ClientOut])
def list_clients(ctx: TenantCtx, paging: Paging) -> Page[ClientOut]:
    ctx.require(Permission.READ)
    rows, nxt = paginate(ctx.session, select(Client), Client, **paging)
    return Page[ClientOut](items=[ClientOut.model_validate(r) for r in rows], next_cursor=nxt)


@router.get("/{client_id}", response_model=ClientOut)
def get_client(client_id: uuid.UUID, ctx: TenantCtx) -> Client:
    ctx.require(Permission.READ)
    return get_client_or_404(ctx, client_id)


@router.patch("/{client_id}", response_model=ClientOut)
def update_client(client_id: uuid.UUID, body: ClientUpdate, ctx: Writer) -> Client:
    row = get_client_or_404(ctx, client_id)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(row, k, v)
    row.updated_at = datetime.now(UTC)
    try:
        ctx.session.flush()
    except IntegrityError as exc:
        raise Conflict("A client with this name already exists.", code="CLIENT_EXISTS") from exc
    audit.record_ctx(ctx, "client.updated", "client", row.id, changes)
    return row

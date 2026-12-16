from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from agentforge.core.deps import Ctx, Paging, requires
from agentforge.core.pagination import Page, paginate
from agentforge.db.models import AuditEvent
from agentforge.domain.permissions import Permission

router = APIRouter(prefix="/audit-events", tags=["audit"])


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    actor_id: uuid.UUID | None
    event_type: str
    target_type: str | None
    target_id: str | None
    payload: dict[str, Any]
    request_id: str | None
    created_at: datetime


@router.get("", response_model=Page[AuditEventOut])
def list_audit_events(
    ctx: Annotated[Ctx, Depends(requires(Permission.AUDIT_READ))],
    paging: Paging,
    event_type: Annotated[str | None, Query(max_length=100)] = None,
    target_id: Annotated[str | None, Query(max_length=64)] = None,
) -> Page[AuditEventOut]:
    stmt = select(AuditEvent)
    if event_type:
        stmt = stmt.where(AuditEvent.event_type.like(event_type.replace("%", "") + "%"))
    if target_id:
        stmt = stmt.where(AuditEvent.target_id == target_id)
    rows, nxt = paginate(ctx.session, stmt, AuditEvent, **paging)
    return Page[AuditEventOut](items=[AuditEventOut.model_validate(r) for r in rows], next_cursor=nxt)

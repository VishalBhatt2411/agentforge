"""Append-only audit trail. Every security-relevant action calls :func:`record`."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from agentforge.core.logging import redact_obj, request_id_var
from agentforge.db.models import AuditEvent

if TYPE_CHECKING:
    from agentforge.core.deps import Ctx


def record(
    session: Session,
    *,
    org_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    event_type: str,
    target_type: str | None = None,
    target_id: object | None = None,
    payload: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        organization_id=org_id,
        actor_id=actor_id,
        event_type=event_type,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        payload=redact_obj(payload or {}),
        request_id=request_id_var.get(),
    )
    session.add(event)
    session.flush()
    return event


def record_ctx(
    ctx: Ctx,
    event_type: str,
    target_type: str | None = None,
    target_id: object | None = None,
    payload: dict[str, Any] | None = None,
) -> AuditEvent:
    return record(
        ctx.session,
        org_id=ctx.org_id,
        actor_id=ctx.user.id,
        event_type=event_type,
        target_type=target_type,
        target_id=target_id,
        payload=payload,
    )

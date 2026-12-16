"""salesforce.discovery — metadata-only inventory snapshot (FR-008/FR-009)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from agentforge.core.errors import AgentForgeError
from agentforge.db.models import OrgInventorySnapshot, SfConnection
from agentforge.domain.enums import ConnectionStatus, JobType
from agentforge.integrations.salesforce import discovery as sf_discovery
from agentforge.integrations.salesforce.errors import SalesforceAuthError, SalesforceError
from agentforge.modules.audit import service as audit
from agentforge.modules.salesforce import service as sf_service
from agentforge.modules.salesforce import vault
from agentforge.worker.runner import JobContext, PermanentJobError, RetryableJobError, register


@register(JobType.DISCOVERY)
def run_discovery(ctx: JobContext) -> dict[str, Any]:
    conn_id = uuid.UUID(ctx.payload["connection_id"])
    extra: list[str] = list(ctx.payload.get("extra_objects") or [])

    with ctx.scoped() as ts:  # txn 1: load + create the running snapshot
        conn = ts.session.execute(select(SfConnection).where(SfConnection.id == conn_id)).scalar_one_or_none()
        if conn is None or conn.status != ConnectionStatus.CONNECTED.value:
            raise PermanentJobError("The connection is not available.", code="CONNECTION_NOT_CONNECTED")
        try:
            client, refreshed = sf_service.open_client_detached(conn)
        except AgentForgeError as exc:
            raise PermanentJobError(exc.message, code=exc.code) from exc
        snap = OrgInventorySnapshot(
            organization_id=ctx.org_id,
            connection_id=conn_id,
            sf_org_id=conn.sf_org_id,
            api_version=conn.api_version or client.api_version,
            status="running",
        )
        ts.session.add(snap)
        ts.session.flush()
        snap_id, sf_org_id = snap.id, conn.sf_org_id
    ctx.event("Discovery started", data={"connection_id": str(conn_id)})

    try:  # network work happens with no open DB transaction
        with client:
            inv = sf_discovery.discover(client, sf_org_id=sf_org_id, extra_objects=extra)
    except SalesforceAuthError as exc:
        _finish_failed(ctx, snap_id, conn_id, "auth", expired=True)
        raise PermanentJobError(
            "Salesforce rejected the stored credentials; reconnect the org.", code="SF_AUTH"
        ) from exc
    except SalesforceError as exc:
        _finish_failed(ctx, snap_id, conn_id, f"http_{exc.status}")
        raise RetryableJobError(f"Salesforce unavailable (HTTP {exc.status})") from exc

    with ctx.scoped() as ts:  # txn 2: persist results (+ refreshed token, if any)
        snap = ts.session.execute(
            select(OrgInventorySnapshot).where(OrgInventorySnapshot.id == snap_id)
        ).scalar_one()
        snap.objects, snap.flows, snap.apex_actions = inv.objects, inv.flows, inv.apex_actions
        snap.permission_sets, snap.agentforce, snap.warnings = (
            inv.permission_sets,
            inv.agentforce,
            inv.warnings,
        )
        snap.status, snap.completed_at = inv.status, datetime.now(UTC)
        conn = ts.session.execute(select(SfConnection).where(SfConnection.id == conn_id)).scalar_one()
        conn.readiness = inv.agentforce
        conn.last_verified_at = datetime.now(UTC)
        bundle = refreshed()
        if bundle is not None:
            conn.token_envelope = vault.seal(conn.id, bundle)
        audit.record(
            ts.session,
            org_id=ctx.org_id,
            actor_id=ctx.user_id,
            event_type="connection.discovery_completed",
            target_type="sf_connection",
            target_id=conn_id,
            payload={
                "snapshot_id": str(snap_id),
                "status": inv.status,
                "objects": len(inv.objects),
                "flows": len(inv.flows),
                "apex_actions": len(inv.apex_actions),
                "warnings": len(inv.warnings),
            },
        )
    ctx.event("Discovery finished", data={"status": inv.status, "warnings": inv.warnings})
    return {"snapshot_id": str(snap_id), "status": inv.status, "warnings": inv.warnings}


def _finish_failed(
    ctx: JobContext, snap_id: uuid.UUID, conn_id: uuid.UUID, reason: str, *, expired: bool = False
) -> None:
    with ctx.scoped() as ts:
        snap = ts.session.execute(
            select(OrgInventorySnapshot).where(OrgInventorySnapshot.id == snap_id)
        ).scalar_one()
        snap.status, snap.completed_at, snap.warnings = (
            "failed",
            datetime.now(UTC),
            [f"discovery failed: {reason}"],
        )
        if expired:
            conn = ts.session.execute(select(SfConnection).where(SfConnection.id == conn_id)).scalar_one()
            conn.status = ConnectionStatus.EXPIRED.value

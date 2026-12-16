"""Worker-side: turn a stored connection into a *verified, fresh* org session (no DB transaction held while talking to SF)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from agentforge.core.config import get_settings
from agentforge.core.crypto import CryptoError
from agentforge.db.models import SfConnection
from agentforge.domain.enums import ConnectionStatus, OrgType
from agentforge.domain.environment import classify_org, to_18_char_id
from agentforge.integrations.salesforce import oauth
from agentforge.integrations.salesforce.client import SalesforceClient
from agentforge.integrations.salesforce.errors import SalesforceAuthError, SalesforceError
from agentforge.modules.salesforce import vault
from agentforge.worker.runner import JobContext, PermanentJobError, RetryableJobError


@dataclass(frozen=True)
class ConnectionSnapshot:
    """Plain values copied out of the ORM row so the transaction can close before network I/O."""

    id: uuid.UUID
    client_id: uuid.UUID
    status: str
    org_type: str
    sf_org_id: str
    instance_url: str
    api_version: str
    deploy_enabled: bool
    envelope: bytes | None
    scopes: list[str]

    @classmethod
    def of(cls, c: SfConnection) -> ConnectionSnapshot:
        return cls(
            c.id,
            c.client_id,
            c.status,
            c.org_type,
            c.sf_org_id,
            c.instance_url,
            c.api_version or get_settings().salesforce_default_api_version,
            c.deploy_enabled,
            c.token_envelope,
            list(c.scopes or []),
        )


@dataclass
class OrgSession:
    instance_url: str
    access_token: str
    api_version: str
    sf_org_id: str
    org_type: OrgType
    refreshed: vault.TokenBundle | None = None


def establish(conn: ConnectionSnapshot) -> OrgSession:
    """Decrypt, refresh on 401, then PROVE the credentials still belong to the connection's org and environment type."""
    if conn.status != ConnectionStatus.CONNECTED.value or conn.envelope is None:
        raise PermanentJobError(
            "The Salesforce connection is not connected.", code="CONNECTION_NOT_CONNECTED"
        )
    try:
        bundle = vault.open_(conn.id, conn.envelope)
    except CryptoError as exc:
        raise PermanentJobError(
            "Stored credentials could not be read; reconnect the org.", code="CREDENTIALS_UNREADABLE"
        ) from exc
    state: dict[str, Any] = {"bundle": bundle, "refreshed": False}

    def refresh() -> str | None:
        b: vault.TokenBundle = state["bundle"]
        if not b.refresh_token:
            return None
        try:
            tok = oauth.refresh_access_token(
                get_settings(), instance_url=b.instance_url, refresh_token=b.refresh_token
            )
        except SalesforceAuthError:
            return None
        state["bundle"] = vault.TokenBundle(
            tok.access_token, tok.refresh_token or b.refresh_token, b.instance_url
        )
        state["refreshed"] = True
        return tok.access_token

    try:
        with SalesforceClient(
            bundle.instance_url, bundle.access_token, conn.api_version, on_unauthorized=refresh
        ) as sf:
            org = sf.organization()
            token = sf.access_token
    except SalesforceAuthError as exc:
        raise PermanentJobError(
            "Salesforce rejected the stored credentials; reconnect the org.", code="SF_AUTH"
        ) from exc
    except SalesforceError as exc:
        raise RetryableJobError(f"Salesforce unavailable (HTTP {exc.status})") from exc
    try:
        live_id = to_18_char_id(str(org["Id"]))
    except ValueError:
        live_id = "unverifiable"
    live_type = classify_org(
        is_sandbox=bool(org.get("IsSandbox")), organization_type=org.get("OrganizationType")
    )
    if live_id != conn.sf_org_id or live_type.value != conn.org_type:
        raise PermanentJobError(
            "The org behind these credentials no longer matches the connection.",
            code="LIVE_ORG_MISMATCH",
            details={
                "expected": conn.sf_org_id,
                "live": live_id,
                "expected_type": conn.org_type,
                "live_type": live_type.value,
            },
        )
    return OrgSession(
        instance_url=bundle.instance_url,
        access_token=token,
        api_version=conn.api_version,
        sf_org_id=live_id,
        org_type=live_type,
        refreshed=state["bundle"] if state["refreshed"] else None,
    )


def persist_refresh(ctx: JobContext, conn_id: uuid.UUID, session: OrgSession) -> None:
    if session.refreshed is None:
        return
    with ctx.scoped() as ts:
        row = ts.session.execute(select(SfConnection).where(SfConnection.id == conn_id)).scalar_one()
        row.token_envelope = vault.seal(row.id, session.refreshed)

"""Salesforce connection lifecycle: OAuth (PKCE), identity + environment verification, test, disconnect, discovery."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from agentforge.core.config import get_settings
from agentforge.core.crypto import CryptoError
from agentforge.core.deps import Ctx
from agentforge.core.errors import (
    Conflict,
    Forbidden,
    NotFound,
    PreconditionFailed,
    UpstreamError,
    ValidationFailed,
)
from agentforge.db.models import Client, Job, OAuthState, OrgInventorySnapshot, SfConnection
from agentforge.domain.approval import ALLOWED_OAUTH_SCOPES
from agentforge.domain.enums import ConnectionStatus, JobType, OrgType
from agentforge.domain.environment import classify_org, to_18_char_id
from agentforge.domain.permissions import Permission
from agentforge.integrations.salesforce import oauth
from agentforge.integrations.salesforce.client import SalesforceClient
from agentforge.integrations.salesforce.errors import SalesforceAuthError, SalesforceError, UnsafeInstanceUrl
from agentforge.modules.audit import service as audit
from agentforge.modules.jobs import service as jobs
from agentforge.modules.salesforce import vault
from agentforge.modules.salesforce.schemas import ConnectionTestOut

log = logging.getLogger(__name__)
STATE_TTL = timedelta(minutes=10)


# ───────────────────────────── helpers ─────────────────────────────


def get_connection(ctx: Ctx, connection_id: uuid.UUID) -> SfConnection:
    row = ctx.session.execute(
        select(SfConnection).where(SfConnection.id == connection_id)
    ).scalar_one_or_none()
    if row is None:
        raise NotFound("Salesforce connection not found.", code="CONNECTION_NOT_FOUND")
    return row


def _build_client(conn: SfConnection, *, persist: bool) -> tuple[SalesforceClient, dict[str, object]]:
    if conn.status == ConnectionStatus.DISCONNECTED or conn.token_envelope is None:
        raise PreconditionFailed("This connection is disconnected.", code="CONNECTION_DISCONNECTED")
    try:
        bundle = vault.open_(conn.id, conn.token_envelope)
    except CryptoError as exc:
        conn.status = ConnectionStatus.ERROR
        raise UpstreamError(
            "Stored credentials could not be read; reconnect the org.", code="CREDENTIALS_UNREADABLE"
        ) from exc
    state: dict[str, object] = {"bundle": bundle, "refreshed": False, "expired": False}

    def refresh() -> str | None:
        b = state["bundle"]
        assert isinstance(b, vault.TokenBundle)
        if not b.refresh_token:
            state["expired"] = True
            return None
        try:
            tok = oauth.refresh_access_token(
                get_settings(), instance_url=b.instance_url, refresh_token=b.refresh_token
            )
        except SalesforceAuthError:
            state["expired"] = True
            if persist:
                conn.status = ConnectionStatus.EXPIRED
            return None
        new = vault.TokenBundle(tok.access_token, tok.refresh_token or b.refresh_token, b.instance_url)
        state["bundle"], state["refreshed"] = new, True
        if persist:
            conn.token_envelope = vault.seal(conn.id, new)
        return new.access_token

    client = SalesforceClient(
        bundle.instance_url,
        bundle.access_token,
        conn.api_version or get_settings().salesforce_default_api_version,
        on_unauthorized=refresh,
    )
    return client, state


def open_client(conn: SfConnection) -> SalesforceClient:
    """Decrypt this connection's tokens and build a read-only client that refreshes once on 401 (persisted in-session)."""
    return _build_client(conn, persist=True)[0]


def open_client_detached(
    conn: SfConnection,
) -> tuple[SalesforceClient, Callable[[], vault.TokenBundle | None]]:
    """For long-running work done *outside* a DB transaction. The callable returns a refreshed bundle (or None) so the
    caller can persist it in a short follow-up transaction."""
    client, state = _build_client(conn, persist=False)

    def refreshed() -> vault.TokenBundle | None:
        b = state["bundle"]
        return b if state["refreshed"] and isinstance(b, vault.TokenBundle) else None

    return client, refreshed


def _pick_api_version(versions: list[str]) -> str:
    return versions[-1] if versions else get_settings().salesforce_default_api_version


# ───────────────────────────── connect flow ─────────────────────────────


def start_connect(ctx: Ctx, client_id: uuid.UUID, declared: OrgType, label: str) -> tuple[str, datetime]:
    ctx.require(Permission.CONNECTIONS_MANAGE)
    settings = get_settings()
    if ctx.session.execute(select(Client.id).where(Client.id == client_id)).scalar_one_or_none() is None:
        raise NotFound("Client not found.", code="CLIENT_NOT_FOUND")
    if declared is OrgType.PRODUCTION and not ctx.org.production_deployments_enabled:
        # Connecting production for *discovery only* is allowed; the flag gates deployments, not connections.
        log.info("production connection started (deployments remain disabled by policy)")
    pk = oauth.new_pkce()
    state = oauth.new_state()
    state_id = uuid.uuid4()
    expires = datetime.now(UTC) + STATE_TTL
    ctx.session.add(
        OAuthState(
            id=state_id,
            organization_id=ctx.org_id,
            user_id=ctx.user.id,
            client_id=client_id,
            state_hash=oauth.hash_state(state),
            verifier_envelope=vault.seal_verifier(state_id, pk.verifier),
            declared_org_type=declared.value,
            label=label,
            redirect_uri=settings.salesforce_redirect_uri,
            expires_at=expires,
        )
    )
    ctx.session.flush()
    url = oauth.authorize_url(
        settings,
        declared=declared,
        state=state,
        challenge=pk.challenge,
        redirect_uri=settings.salesforce_redirect_uri,
    )
    audit.record_ctx(
        ctx, "connection.oauth_started", "client", client_id, {"declared": declared.value, "label": label}
    )
    return url, expires


def complete_connect(ctx: Ctx, code: str, state: str) -> SfConnection:
    ctx.require(Permission.CONNECTIONS_MANAGE)
    settings = get_settings()
    row = ctx.session.execute(
        select(OAuthState).where(OAuthState.state_hash == oauth.hash_state(state))
    ).scalar_one_or_none()
    # Same error for unknown / other user's / expired / replayed state — no oracle.
    invalid = ValidationFailed(
        "The authorization attempt is invalid or has expired. Start again.", code="OAUTH_STATE_INVALID"
    )
    if (
        row is None
        or row.user_id != ctx.user.id
        or row.consumed_at is not None
        or row.expires_at < datetime.now(UTC)
    ):
        raise invalid
    row.consumed_at = datetime.now(UTC)  # single use, even if the exchange below fails
    ctx.ts.commit()

    declared = OrgType(row.declared_org_type)
    verifier = vault.open_verifier(row.id, row.verifier_envelope)
    try:
        tok = oauth.exchange_code(
            settings, declared=declared, code=code, verifier=verifier, redirect_uri=row.redirect_uri
        )
    except SalesforceAuthError as exc:
        audit.record_ctx(
            ctx,
            "connection.oauth_failed",
            "client",
            row.client_id,
            {"reason": exc.error_code or "auth_error"},
        )
        ctx.ts.commit()
        raise ValidationFailed(
            "Salesforce did not accept the authorization.", code="OAUTH_EXCHANGE_FAILED"
        ) from exc
    except (UnsafeInstanceUrl, SalesforceError) as exc:
        raise UpstreamError(
            "Salesforce returned an unusable response.", code="OAUTH_RESPONSE_UNSAFE"
        ) from exc

    granted = set(tok.scopes())
    if not granted <= ALLOWED_OAUTH_SCOPES:
        oauth.revoke(settings, instance_url=tok.instance_url, token=tok.refresh_token or tok.access_token)
        extra = ", ".join(sorted(granted - ALLOWED_OAUTH_SCOPES))
        audit.record_ctx(
            ctx,
            "connection.rejected_scopes",
            "client",
            row.client_id,
            {"extra_scopes": sorted(granted - ALLOWED_OAUTH_SCOPES)},
        )
        ctx.ts.commit()
        raise PreconditionFailed(
            f"The connected app grants more access than AgentForge needs ({extra}). Limit it to: api, refresh_token.",
            code="SCOPES_EXCESSIVE",
        )

    try:
        with SalesforceClient(
            tok.instance_url, tok.access_token, settings.salesforce_default_api_version
        ) as sf:
            versions = sf.supported_versions()
            api_version = _pick_api_version(versions)
            sf.api_version = api_version
            info = sf.userinfo()
            org = sf.organization()
    except SalesforceError as exc:
        raise UpstreamError(
            "Could not verify the Salesforce org identity.", code="ORG_VERIFICATION_FAILED"
        ) from exc

    try:
        sf_org_id = to_18_char_id(str(org["Id"]))
        info_org = to_18_char_id(str(info.get("organization_id", "")))
    except ValueError as exc:
        raise UpstreamError("Salesforce returned an invalid org id.", code="ORG_VERIFICATION_FAILED") from exc
    if info_org != sf_org_id:
        raise UpstreamError(
            "Salesforce identity and organization records disagree.", code="ORG_VERIFICATION_FAILED"
        )

    actual = classify_org(
        is_sandbox=bool(org.get("IsSandbox")), organization_type=org.get("OrganizationType")
    )
    if actual is not declared:
        oauth.revoke(settings, instance_url=tok.instance_url, token=tok.refresh_token or tok.access_token)
        audit.record_ctx(
            ctx,
            "connection.rejected_type_mismatch",
            "client",
            row.client_id,
            {"declared": declared.value, "actual": actual.value, "sf_org_id": sf_org_id},
        )
        ctx.ts.commit()
        raise PreconditionFailed(
            f"You selected {declared.value.replace('_', ' ')} but this org is a {actual.value.replace('_', ' ')}. "
            "Choose the matching environment and connect again.",
            code="ORG_TYPE_MISMATCH",
            details={"declared": declared.value, "actual": actual.value},
        )

    existing = ctx.session.execute(
        select(SfConnection).where(
            SfConnection.client_id == row.client_id,
            SfConnection.sf_org_id == sf_org_id,
            SfConnection.status != ConnectionStatus.DISCONNECTED.value,
        )
    ).scalar_one_or_none()
    bundle = vault.TokenBundle(tok.access_token, tok.refresh_token, tok.instance_url)
    now = datetime.now(UTC)
    if (
        existing is not None
    ):  # re-authorisation of the same org: replace credentials, keep identity (immutable)
        existing.token_envelope = vault.seal(existing.id, bundle)
        existing.status, existing.scopes, existing.api_version = (
            ConnectionStatus.CONNECTED.value,
            sorted(granted),
            api_version,
        )
        existing.instance_url, existing.username, existing.org_name = (
            tok.instance_url,
            info.get("preferred_username"),
            org.get("Name"),
        )
        existing.last_verified_at, existing.updated_at = now, now
        conn = existing
        event = "connection.reauthorized"
    else:
        conn = SfConnection(
            id=uuid.uuid4(),
            organization_id=ctx.org_id,
            client_id=row.client_id,
            label=row.label,
            declared_org_type=declared.value,
            org_type=actual.value,
            sf_org_id=sf_org_id,
            org_name=org.get("Name"),
            instance_url=tok.instance_url,
            username=info.get("preferred_username"),
            api_version=api_version,
            organization_type_raw=org.get("OrganizationType"),
            scopes=sorted(granted),
            status=ConnectionStatus.CONNECTED.value,
            deploy_enabled=actual
            is not OrgType.PRODUCTION,  # production deploys are opt-in per connection (ADR-0002)
            last_verified_at=now,
            created_by=ctx.user.id,
        )
        conn.token_envelope = vault.seal(conn.id, bundle)
        ctx.session.add(conn)
        event = "connection.created"
    try:
        ctx.session.flush()
    except IntegrityError as exc:
        raise Conflict("This org is already connected for this client.", code="CONNECTION_EXISTS") from exc
    audit.record_ctx(
        ctx,
        event,
        "sf_connection",
        conn.id,
        {
            "client_id": str(row.client_id),
            "sf_org_id": sf_org_id,
            "org_type": actual.value,
            "api_version": api_version,
            "scopes": sorted(granted),
        },
    )
    return conn


# ───────────────────────────── operations ─────────────────────────────


def test_connection(ctx: Ctx, conn: SfConnection) -> ConnectionTestOut:
    ctx.require(Permission.CONNECTIONS_MANAGE)
    try:
        with open_client(conn) as sf:
            org = sf.organization()
            versions = sf.supported_versions()
    except SalesforceAuthError:
        conn.status = (
            ConnectionStatus.EXPIRED.value if conn.status != ConnectionStatus.REVOKED.value else conn.status
        )
        audit.record_ctx(ctx, "connection.test_failed", "sf_connection", conn.id, {"reason": "auth"})
        return ConnectionTestOut(
            ok=False,
            status=ConnectionStatus(conn.status),
            message="Salesforce rejected the stored credentials. Reconnect the org.",
        )
    except SalesforceError as exc:
        return ConnectionTestOut(
            ok=False,
            status=ConnectionStatus(conn.status),
            message=f"Salesforce is unavailable (HTTP {exc.status}).",
        )
    try:
        live_id = to_18_char_id(str(org["Id"]))
    except ValueError:
        live_id = "unverifiable"
    live_type = classify_org(
        is_sandbox=bool(org.get("IsSandbox")), organization_type=org.get("OrganizationType")
    )
    if live_id != conn.sf_org_id or live_type.value != conn.org_type:
        conn.status = ConnectionStatus.ERROR.value
        audit.record_ctx(
            ctx,
            "connection.identity_mismatch",
            "sf_connection",
            conn.id,
            {"expected": conn.sf_org_id, "live": live_id, "live_type": live_type.value},
        )
        return ConnectionTestOut(
            ok=False,
            status=ConnectionStatus.ERROR,
            org_type=live_type,
            sf_org_id=live_id,
            message="The org behind these credentials no longer matches this connection.",
        )
    conn.api_version = _pick_api_version(versions)
    conn.status = ConnectionStatus.CONNECTED.value
    conn.last_verified_at = datetime.now(UTC)
    return ConnectionTestOut(
        ok=True,
        status=ConnectionStatus.CONNECTED,
        org_type=live_type,
        sf_org_id=live_id,
        api_version=conn.api_version,
        message="Connection verified.",
    )


def disconnect(ctx: Ctx, conn: SfConnection) -> None:
    ctx.require(Permission.CONNECTIONS_MANAGE)
    if conn.status == ConnectionStatus.DISCONNECTED:
        return
    if conn.token_envelope is not None:
        try:
            b = vault.open_(conn.id, conn.token_envelope)
            oauth.revoke(get_settings(), instance_url=b.instance_url, token=b.refresh_token or b.access_token)
        except CryptoError:
            pass
    conn.token_envelope, conn.status, conn.deploy_enabled = None, ConnectionStatus.DISCONNECTED.value, False
    conn.updated_at = datetime.now(UTC)
    audit.record_ctx(ctx, "connection.disconnected", "sf_connection", conn.id, {"sf_org_id": conn.sf_org_id})


def set_deploy_enabled(ctx: Ctx, conn: SfConnection, enabled: bool) -> None:
    if conn.org_type == OrgType.PRODUCTION.value:
        ctx.require(Permission.POLICY_MANAGE)  # OWNER only
        if enabled and not ctx.org.production_deployments_enabled:
            raise PreconditionFailed(
                "Enable production deployments in the organization policy first.",
                code="PRODUCTION_DISABLED_BY_POLICY",
            )
    else:
        ctx.require(Permission.CONNECTIONS_MANAGE)
    if conn.status != ConnectionStatus.CONNECTED.value and enabled:
        raise PreconditionFailed(
            "Only a connected org can be enabled for deployments.", code="CONNECTION_NOT_CONNECTED"
        )
    before = conn.deploy_enabled
    conn.deploy_enabled = enabled
    audit.record_ctx(
        ctx,
        "connection.deploy_flag_changed",
        "sf_connection",
        conn.id,
        {"before": before, "after": enabled, "org_type": conn.org_type},
    )


def enqueue_discovery(ctx: Ctx, conn: SfConnection, extra_objects: list[str], idem: str | None) -> Job:
    ctx.require(Permission.CONNECTIONS_MANAGE)
    if conn.status != ConnectionStatus.CONNECTED.value:
        raise PreconditionFailed("Connect the org before running discovery.", code="CONNECTION_NOT_CONNECTED")
    job, created = jobs.enqueue(
        ctx.session,
        org_id=ctx.org_id,
        job_type=JobType.DISCOVERY,
        created_by=ctx.user.id,
        idempotency_key=idem,
        payload={"connection_id": str(conn.id), "extra_objects": extra_objects},
    )
    if created:
        audit.record_ctx(
            ctx, "connection.discovery_requested", "sf_connection", conn.id, {"job_id": str(job.id)}
        )
    return job


def latest_snapshot(ctx: Ctx, connection_id: uuid.UUID) -> OrgInventorySnapshot:
    snap = ctx.session.execute(
        select(OrgInventorySnapshot)
        .where(OrgInventorySnapshot.connection_id == connection_id)
        .order_by(OrgInventorySnapshot.started_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if snap is None:
        raise NotFound("No discovery has run for this connection yet.", code="INVENTORY_NOT_FOUND")
    return snap


_ = (Forbidden,)

"""FastAPI dependencies: authentication → user → tenant-scoped transactional context → permission checks."""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from agentforge.core.db import TenantSession, scoped_session, session_factory
from agentforge.core.errors import Forbidden, NotFound, Unauthorized, ValidationFailed
from agentforge.core.logging import organization_id_var
from agentforge.core.security import get_verifier
from agentforge.db.models import Membership, Organization
from agentforge.domain.enums import MembershipStatus, Role
from agentforge.domain.environment import TenantPolicy
from agentforge.domain.permissions import Permission, has_permission

log = logging.getLogger(__name__)
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class UserContext:
    id: uuid.UUID
    email: str
    name: str | None


@dataclass
class Ctx:
    """Everything a handler needs: one tenant-scoped transaction, the caller, their role and the tenant policy."""

    ts: TenantSession
    org_id: uuid.UUID
    user: UserContext
    role: Role
    org: Organization
    request_id: str

    @property
    def session(self) -> Session:
        return self.ts.session

    @property
    def policy(self) -> TenantPolicy:
        return TenantPolicy(
            production_deployments_enabled=self.org.production_deployments_enabled,
            allow_self_approval=self.org.allow_self_approval,
            validation_freshness_hours=self.org.validation_freshness_hours,
        )

    def require(self, permission: Permission) -> None:
        if not has_permission(self.role, permission):
            raise Forbidden(
                f"Your role ({self.role.value}) does not allow this action.",
                code="PERMISSION_DENIED",
                details={"required": permission.value},
            )


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "") or ""


def _bootstrap_user(token: str) -> UserContext:
    claims = get_verifier().verify(token)
    with scoped_session(org_id=None, user_id=None) as ts:
        uid = ts.session.execute(
            text("SELECT af_upsert_user(:s, :e, :n)"),
            {"s": claims.subject, "e": claims.email, "n": claims.name},
        ).scalar_one()
    return UserContext(id=uuid.UUID(str(uid)), email=claims.email, name=claims.name)


def current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> UserContext:
    if creds is None or creds.scheme.lower() != "bearer":
        raise Unauthorized("Missing bearer token.", code="TOKEN_MISSING")
    return _bootstrap_user(creds.credentials)


def accept_pending_invitations(user: UserContext) -> int:
    with scoped_session(org_id=None, user_id=user.id) as ts:
        n = ts.session.execute(
            text("SELECT af_accept_invitations(:u, :e)"), {"u": user.id, "e": user.email}
        ).scalar_one()
    return int(n)


def tenant_context(
    request: Request,
    user: Annotated[UserContext, Depends(current_user)],
    x_organization_id: Annotated[str | None, Header()] = None,
) -> Iterator[Ctx]:
    if not x_organization_id:
        raise ValidationFailed("The X-Organization-Id header is required.", code="ORG_HEADER_MISSING")
    try:
        org_id = uuid.UUID(x_organization_id)
    except ValueError as exc:
        raise ValidationFailed("X-Organization-Id must be a UUID.", code="ORG_HEADER_INVALID") from exc

    session = session_factory("app")()
    try:
        ts = TenantSession(session, org_id, user.id)
        membership = session.execute(
            select(Membership).where(Membership.organization_id == org_id, Membership.user_id == user.id)
        ).scalar_one_or_none()
        if membership is None:
            # The invitation may have been issued after the user's last login — accept and retry once.
            session.rollback()
            if accept_pending_invitations(user):
                ts = TenantSession(session, org_id, user.id)
                membership = session.execute(
                    select(Membership).where(
                        Membership.organization_id == org_id, Membership.user_id == user.id
                    )
                ).scalar_one_or_none()
        # Same response for "no such org" and "not a member": never reveal that a tenant exists.
        if membership is None or membership.status != MembershipStatus.ACTIVE:
            log.warning(
                "tenant access denied",
                extra={"extra_fields": {"user_id": str(user.id), "org_id": str(org_id)}},
            )
            raise NotFound("Organization not found.", code="ORG_NOT_FOUND")
        org = session.execute(select(Organization).where(Organization.id == org_id)).scalar_one()
        if org.status != "active":
            raise Forbidden("This organization is suspended.", code="ORG_SUSPENDED")
        organization_id_var.set(str(org_id))
        yield Ctx(
            ts=ts,
            org_id=org_id,
            user=user,
            role=Role(membership.role),
            org=org,
            request_id=_request_id(request),
        )
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


# `scope="function"`: commit happens before the response is sent, so a commit failure becomes a 500, not a lie.
TenantCtx = Annotated[Ctx, Depends(tenant_context, scope="function")]
CurrentUser = Annotated[UserContext, Depends(current_user)]


def requires(permission: Permission) -> Callable[..., Ctx]:
    def dependency(ctx: TenantCtx) -> Ctx:
        ctx.require(permission)
        return ctx

    return dependency


def idempotency_key(
    request: Request,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=100)] = None,
) -> str | None:
    """Client keys are scoped to (method, path) and hashed into a ``c:`` namespace, so they can neither collide across
    endpoints nor with the server-generated keys the worker uses (``reconcile:…``, ``sys:…``)."""
    if idempotency_key is None:
        return None
    scope = f"{request.method} {request.url.path} {idempotency_key}"
    return "c:" + hashlib.sha256(scope.encode()).hexdigest()[:48]


IdempotencyKey = Annotated[str | None, Depends(idempotency_key)]


def paging(limit: int = 50, cursor: str | None = None) -> dict[str, Any]:
    return {"limit": max(1, min(limit, 200)), "cursor": cursor}


Paging = Annotated[dict[str, Any], Depends(paging)]

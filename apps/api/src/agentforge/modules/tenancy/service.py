"""Tenancy use-cases: organizations, membership, invitations, tenant policy."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agentforge.core.db import scoped_session
from agentforge.core.deps import Ctx, UserContext
from agentforge.core.errors import Conflict, Forbidden, NotFound, PreconditionFailed
from agentforge.db.models import Invitation, Membership, Organization, User
from agentforge.domain.enums import MembershipStatus, Role
from agentforge.domain.permissions import Permission
from agentforge.modules.audit import service as audit
from agentforge.modules.tenancy.schemas import (
    InvitationCreate,
    MemberOut,
    MembershipOut,
    MemberUpdate,
    OrganizationOut,
    PolicyUpdate,
)

INVITATION_TTL = timedelta(days=7)


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:90]
    if len(slug) < 3:
        slug = f"org-{uuid.uuid4().hex[:8]}"
    return slug


def create_organization(user: UserContext, name: str, slug: str | None) -> OrganizationOut:
    final_slug = slug or f"{slugify(name)}-{uuid.uuid4().hex[:4]}"
    try:
        with scoped_session(org_id=None, user_id=user.id) as ts:
            org_id = ts.session.execute(
                text("SELECT af_create_organization(:u, :n, :s)"), {"u": user.id, "n": name, "s": final_slug}
            ).scalar_one()
    except IntegrityError as exc:
        raise Conflict("That organization slug is already taken.", code="SLUG_TAKEN") from exc
    with scoped_session(org_id=uuid.UUID(str(org_id)), user_id=user.id) as ts:
        org = ts.session.execute(select(Organization).where(Organization.id == org_id)).scalar_one()
        return OrganizationOut(
            id=org.id,
            name=org.name,
            slug=org.slug,
            status=org.status,
            created_at=org.created_at,
            my_role=Role.OWNER,
        )


def list_memberships(user: UserContext) -> list[MembershipOut]:
    with scoped_session(org_id=None, user_id=user.id) as ts:
        rows = ts.session.execute(
            select(Membership, Organization)
            .join(Organization, Organization.id == Membership.organization_id)
            .where(Membership.user_id == user.id)
            .order_by(Organization.name)
        ).all()
        return [
            MembershipOut(
                organization_id=o.id,
                organization_name=o.name,
                organization_slug=o.slug,
                role=Role(m.role),
                status=MembershipStatus(m.status),
            )
            for m, o in rows
        ]


def update_policy(ctx: Ctx, body: PolicyUpdate) -> Organization:
    ctx.require(Permission.POLICY_MANAGE)
    changes = body.model_dump(exclude_none=True)
    before = {k: getattr(ctx.org, k) for k in changes}
    for key, value in changes.items():
        setattr(ctx.org, key, value)
    ctx.session.flush()
    audit.record_ctx(
        ctx, "organization.policy_changed", "organization", ctx.org_id, {"before": before, "after": changes}
    )
    return ctx.org


def _active_owner_count(session: Session, org_id: uuid.UUID) -> int:
    return int(
        session.execute(
            select(func.count())
            .select_from(Membership)
            .where(
                Membership.organization_id == org_id,
                Membership.role == Role.OWNER.value,
                Membership.status == MembershipStatus.ACTIVE.value,
            )
        ).scalar_one()
    )


def list_members(ctx: Ctx) -> list[MemberOut]:
    rows = ctx.session.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == ctx.org_id)
        .order_by(User.email)
    ).all()
    return [
        MemberOut(
            user_id=u.id,
            email=u.email,
            name=u.name,
            role=Role(m.role),
            status=MembershipStatus(m.status),
            created_at=m.created_at,
        )
        for m, u in rows
    ]


def _assert_can_assign(ctx: Ctx, role: Role) -> None:
    if role is Role.OWNER and ctx.role is not Role.OWNER:
        raise Forbidden("Only an OWNER can grant or modify the OWNER role.", code="OWNER_ROLE_RESTRICTED")


def invite(ctx: Ctx, body: InvitationCreate) -> Invitation:
    ctx.require(Permission.MEMBERS_MANAGE)
    _assert_can_assign(ctx, body.role)
    email = body.email.lower()
    inv = Invitation(
        organization_id=ctx.org_id,
        email=email,
        role=body.role.value,
        invited_by=ctx.user.id,
        expires_at=datetime.now(UTC) + INVITATION_TTL,
    )
    ctx.session.add(inv)
    try:
        ctx.session.flush()
    except IntegrityError as exc:
        raise Conflict(
            "A pending invitation for this email already exists.", code="INVITATION_EXISTS"
        ) from exc
    audit.record_ctx(
        ctx, "invitation.created", "invitation", inv.id, {"email": email, "role": body.role.value}
    )
    return inv


def list_invitations(ctx: Ctx) -> list[Invitation]:
    ctx.require(Permission.MEMBERS_MANAGE)
    return list(
        ctx.session.execute(
            select(Invitation).where(Invitation.status == "pending").order_by(Invitation.created_at.desc())
        ).scalars()
    )


def revoke_invitation(ctx: Ctx, invitation_id: uuid.UUID) -> None:
    ctx.require(Permission.MEMBERS_MANAGE)
    inv = ctx.session.execute(select(Invitation).where(Invitation.id == invitation_id)).scalar_one_or_none()
    if inv is None or inv.status != "pending":
        raise NotFound("Pending invitation not found.", code="INVITATION_NOT_FOUND")
    _assert_can_assign(ctx, Role(inv.role))
    inv.status = "revoked"
    audit.record_ctx(ctx, "invitation.revoked", "invitation", inv.id, {"email": inv.email})


def _member(ctx: Ctx, user_id: uuid.UUID) -> Membership:
    m = ctx.session.execute(
        select(Membership).where(Membership.organization_id == ctx.org_id, Membership.user_id == user_id)
    ).scalar_one_or_none()
    if m is None:
        raise NotFound("Member not found.", code="MEMBER_NOT_FOUND")
    return m


def update_member(ctx: Ctx, user_id: uuid.UUID, body: MemberUpdate) -> Membership:
    ctx.require(Permission.MEMBERS_MANAGE)
    m = _member(ctx, user_id)
    if Role(m.role) is Role.OWNER:
        _assert_can_assign(ctx, Role.OWNER)
    if body.role is not None:
        _assert_can_assign(ctx, body.role)
    new_role = body.role.value if body.role else m.role
    new_status = body.status.value if body.status else m.status
    losing_owner = (
        m.role == Role.OWNER.value
        and m.status == "active"
        and (new_role != "OWNER" or new_status != "active")
    )
    if losing_owner and _active_owner_count(ctx.session, ctx.org_id) <= 1:
        raise PreconditionFailed("An organization must keep at least one active OWNER.", code="LAST_OWNER")
    before = {"role": m.role, "status": m.status}
    m.role, m.status = new_role, new_status
    ctx.session.flush()
    audit.record_ctx(
        ctx,
        "member.updated",
        "user",
        user_id,
        {"before": before, "after": {"role": new_role, "status": new_status}},
    )
    return m


def remove_member(ctx: Ctx, user_id: uuid.UUID) -> None:
    ctx.require(Permission.MEMBERS_MANAGE)
    m = _member(ctx, user_id)
    if Role(m.role) is Role.OWNER:
        _assert_can_assign(ctx, Role.OWNER)
        if m.status == "active" and _active_owner_count(ctx.session, ctx.org_id) <= 1:
            raise PreconditionFailed(
                "An organization must keep at least one active OWNER.", code="LAST_OWNER"
            )
    ctx.session.delete(m)
    ctx.session.flush()
    audit.record_ctx(ctx, "member.removed", "user", user_id, {"role": m.role})

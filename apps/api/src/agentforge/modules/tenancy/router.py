from __future__ import annotations

import uuid

from fastapi import APIRouter, Response, status

from agentforge.core.deps import Ctx, CurrentUser, TenantCtx, accept_pending_invitations
from agentforge.core.errors import ValidationFailed
from agentforge.db.models import Organization
from agentforge.domain.enums import Role
from agentforge.domain.permissions import Permission
from agentforge.modules.tenancy import service
from agentforge.modules.tenancy.schemas import (
    InvitationCreate,
    InvitationOut,
    MemberOut,
    MembershipOut,
    MemberUpdate,
    MeOut,
    OrganizationCreate,
    OrganizationOut,
    PolicyOut,
    PolicyUpdate,
)

router = APIRouter(tags=["tenancy"])


def _same_org(ctx: Ctx, org_id: uuid.UUID) -> None:
    if ctx.org_id != org_id:
        raise ValidationFailed(
            "The organization in the path must match X-Organization-Id.", code="ORG_HEADER_MISMATCH"
        )


def _org_out(ctx: Ctx, org: Organization) -> OrganizationOut:
    return OrganizationOut(
        id=org.id,
        name=org.name,
        slug=org.slug,
        status=org.status,
        created_at=org.created_at,
        policy=PolicyOut.model_validate(org),
        my_role=ctx.role,
    )


@router.get("/auth/me", response_model=MeOut)
def me(user: CurrentUser) -> MeOut:
    accept_pending_invitations(user)
    return MeOut(id=user.id, email=user.email, name=user.name, memberships=service.list_memberships(user))


@router.get("/organizations", response_model=list[MembershipOut])
def list_organizations(user: CurrentUser) -> list[MembershipOut]:
    return service.list_memberships(user)


@router.post("/organizations", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
def create_organization(body: OrganizationCreate, user: CurrentUser) -> OrganizationOut:
    return service.create_organization(user, body.name, body.slug)


@router.get("/organizations/{org_id}", response_model=OrganizationOut)
def get_organization(org_id: uuid.UUID, ctx: TenantCtx) -> OrganizationOut:
    _same_org(ctx, org_id)
    return _org_out(ctx, ctx.org)


@router.patch("/organizations/{org_id}/policy", response_model=OrganizationOut)
def patch_policy(org_id: uuid.UUID, body: PolicyUpdate, ctx: TenantCtx) -> OrganizationOut:
    _same_org(ctx, org_id)
    return _org_out(ctx, service.update_policy(ctx, body))


@router.get("/organizations/{org_id}/members", response_model=list[MemberOut])
def list_members(org_id: uuid.UUID, ctx: TenantCtx) -> list[MemberOut]:
    _same_org(ctx, org_id)
    ctx.require(Permission.READ)
    return service.list_members(ctx)


@router.post(
    "/organizations/{org_id}/members",
    response_model=InvitationOut,
    status_code=status.HTTP_201_CREATED,
    summary="Invite a member (creates a pending invitation accepted at the invitee's next sign-in)",
)
def invite_member(org_id: uuid.UUID, body: InvitationCreate, ctx: TenantCtx) -> InvitationOut:
    _same_org(ctx, org_id)
    return InvitationOut.model_validate(service.invite(ctx, body))


@router.patch("/organizations/{org_id}/members/{user_id}", response_model=MemberOut)
def patch_member(org_id: uuid.UUID, user_id: uuid.UUID, body: MemberUpdate, ctx: TenantCtx) -> MemberOut:
    _same_org(ctx, org_id)
    service.update_member(ctx, user_id, body)
    return next(m for m in service.list_members(ctx) if m.user_id == user_id)


@router.delete("/organizations/{org_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_member(org_id: uuid.UUID, user_id: uuid.UUID, ctx: TenantCtx) -> Response:
    _same_org(ctx, org_id)
    service.remove_member(ctx, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/organizations/{org_id}/invitations", response_model=list[InvitationOut])
def list_invitations(org_id: uuid.UUID, ctx: TenantCtx) -> list[InvitationOut]:
    _same_org(ctx, org_id)
    return [InvitationOut.model_validate(i) for i in service.list_invitations(ctx)]


@router.delete("/organizations/{org_id}/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_invitation(org_id: uuid.UUID, invitation_id: uuid.UUID, ctx: TenantCtx) -> Response:
    _same_org(ctx, org_id)
    service.revoke_invitation(ctx, invitation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


_ = Role  # re-exported for OpenAPI enum discovery

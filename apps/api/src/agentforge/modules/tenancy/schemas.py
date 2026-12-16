from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from agentforge.domain.enums import MembershipStatus, Role

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{1,98}[a-z0-9]$")]


class OrganizationCreate(BaseModel):
    name: Name
    slug: Slug | None = None


class PolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    production_deployments_enabled: bool
    allow_self_approval: bool
    validation_freshness_hours: int


class PolicyUpdate(BaseModel):
    production_deployments_enabled: bool | None = None
    allow_self_approval: bool | None = None
    validation_freshness_hours: Annotated[int, Field(ge=1, le=216)] | None = None


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    slug: str
    status: str
    created_at: datetime
    policy: PolicyOut | None = None
    my_role: Role | None = None


class MembershipOut(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    organization_slug: str
    role: Role
    status: MembershipStatus


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str | None
    memberships: list[MembershipOut]


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    name: str | None
    role: Role
    status: MembershipStatus
    created_at: datetime


class MemberUpdate(BaseModel):
    role: Role | None = None
    status: MembershipStatus | None = None


class InvitationCreate(BaseModel):
    email: EmailStr
    role: Role


class InvitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    role: Role
    status: str
    expires_at: datetime
    created_at: datetime

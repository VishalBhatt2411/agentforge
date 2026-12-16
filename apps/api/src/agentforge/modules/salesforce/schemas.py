from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from agentforge.domain.enums import ConnectionStatus, OrgType

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class ConnectStart(BaseModel):
    environment: OrgType = Field(
        description="The environment you intend to connect. It is verified against the org itself."
    )
    label: Label


class ConnectStartOut(BaseModel):
    authorize_url: str
    state_expires_at: datetime


class OAuthCallback(BaseModel):
    code: Annotated[str, StringConstraints(min_length=5, max_length=2000)]
    state: Annotated[str, StringConstraints(min_length=20, max_length=200)]


class ConnectionOut(BaseModel):
    """Never includes tokens, envelopes or secret references (CLAUDE.md §2)."""

    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID
    label: str
    org_type: OrgType
    sf_org_id: str
    org_name: str | None
    instance_url: str
    username: str | None
    api_version: str | None
    scopes: list[str]
    status: ConnectionStatus
    deploy_enabled: bool
    readiness: dict[str, Any]
    last_verified_at: datetime | None
    created_at: datetime


class ConnectionUpdate(BaseModel):
    label: Label | None = None
    deploy_enabled: bool | None = None


class ConnectionTestOut(BaseModel):
    ok: bool
    status: ConnectionStatus
    org_type: OrgType | None = None
    sf_org_id: str | None = None
    api_version: str | None = None
    message: str


class DiscoverRequest(BaseModel):
    extra_objects: list[Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,60}(__c)?$")]] = (
        Field(default_factory=list, max_length=15)
    )


class SnapshotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    connection_id: uuid.UUID
    sf_org_id: str
    api_version: str
    status: str
    objects: list[dict[str, Any]]
    flows: list[dict[str, Any]]
    apex_actions: list[dict[str, Any]]
    permission_sets: list[dict[str, Any]]
    agentforce: dict[str, Any]
    warnings: list[str]
    started_at: datetime
    completed_at: datetime | None

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from agentforge.domain.enums import ProjectStatus

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class ProjectCreate(BaseModel):
    client_id: uuid.UUID
    connection_id: uuid.UUID
    name: Name
    description: Annotated[str, StringConstraints(max_length=4000)] | None = None


class ProjectUpdate(BaseModel):
    expected_version: int = Field(ge=1, description="Optimistic concurrency: the version you last read.")
    name: Name | None = None
    description: Annotated[str, StringConstraints(max_length=4000)] | None = None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    client_id: uuid.UUID
    connection_id: uuid.UUID
    name: str
    description: str | None
    agent_family: str
    template_family: str
    target_api_version: str
    status: ProjectStatus
    version: int
    created_at: datetime
    updated_at: datetime


class RequirementCreate(BaseModel):
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=200_000)]


class RequirementSummary(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    version: int
    source: Literal["text", "upload"]
    filename: str | None
    status: Literal["draft", "analyzed"]
    preview: str
    created_at: datetime


class RequirementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    version: int
    source: Literal["text", "upload"]
    filename: str | None
    content: str
    content_sha256: str
    status: Literal["draft", "analyzed"]
    analysis: dict[str, Any] | None
    created_at: datetime

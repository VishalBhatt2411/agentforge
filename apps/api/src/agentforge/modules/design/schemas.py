from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints

from agentforge.domain.enums import SpecStatus


class GenerateSpecRequest(BaseModel):
    requirement_id: uuid.UUID
    snapshot_id: uuid.UUID | None = Field(
        default=None, description="Defaults to the latest completed discovery of the project's connection."
    )


class SpecUpdate(BaseModel):
    expected_row_version: int = Field(ge=1)
    spec: dict[str, Any]


class ReviewComment(BaseModel):
    comment: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]


class Finding(BaseModel):
    severity: str
    code: str
    message: str
    path: str


class SpecSummary(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    version: int
    status: SpecStatus
    requirement_id: uuid.UUID | None
    snapshot_id: uuid.UUID | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    created_at: datetime
    error_count: int
    warning_count: int


class SpecOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    version: int
    status: SpecStatus
    row_version: int
    requirement_id: uuid.UUID | None
    snapshot_id: uuid.UUID | None
    schema_version: str
    spec: dict[str, Any]
    findings: list[Finding]
    approvable: bool
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    created_by: uuid.UUID | None
    created_at: datetime

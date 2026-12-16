from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class GenerateRequest(BaseModel):
    spec_id: uuid.UUID | None = None  # defaults to the project's approved spec


class GenerationRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    spec_id: uuid.UUID
    api_version: str
    template_set: dict[str, Any]
    status: str
    error: dict[str, Any] | None
    created_at: datetime
    job_id: uuid.UUID | None = None


class PackageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    spec_id: uuid.UUID
    generation_run_id: uuid.UUID
    checksum: str
    api_version: str
    template_set: dict[str, Any]
    manifest: dict[str, Any]
    file_count: int
    size_bytes: int
    unverified_templates: bool
    status: str
    created_at: datetime


class TemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    template_key: str
    version: str
    family: str
    agent_family: str
    api_min: str
    api_max: str
    status: str
    verification: str
    verified_with: dict[str, Any]
    source_checksum: str


class FileOut(BaseModel):
    path: str
    sha256: str
    size: int
    content: str

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class ValidateRequest(BaseModel):
    kind: Literal["static", "cli_agent_validate", "cli_deploy_validate"] = "static"
    connection_id: uuid.UUID | None = None  # defaults to the project's connection (CLI kinds only)


class ValidationRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    package_id: uuid.UUID
    package_checksum: str
    connection_id: uuid.UUID | None
    sf_org_id: str | None
    kind: str
    status: str
    results: dict[str, Any]
    sf_job_id: str | None
    validator_version: str
    created_at: datetime
    finished_at: datetime | None
    job_id: uuid.UUID | None = None

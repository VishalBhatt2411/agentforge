from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class TestCaseOut(BaseModel):
    __test__ = False
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    spec_id: uuid.UUID
    version: int
    test_name: str
    test_type: str
    definition: dict[str, Any]


class TestRunRequest(BaseModel):
    __test__ = False
    connection_id: uuid.UUID | None = None


class TestRunOut(BaseModel):
    __test__ = False
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    package_id: uuid.UUID
    package_checksum: str
    connection_id: uuid.UUID
    org_type: str
    status: str
    results: dict[str, Any]
    sf_run_id: str | None
    created_at: datetime
    finished_at: datetime | None
    job_id: uuid.UUID | None = None

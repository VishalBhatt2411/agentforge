from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DeploymentCreate(BaseModel):
    package_id: uuid.UUID
    connection_id: uuid.UUID | None = None  # defaults to the project's connection
    notes: str | None = Field(default=None, max_length=2000)


class ApproveBody(BaseModel):
    comments: str | None = Field(default=None, max_length=2000)


class RejectBody(BaseModel):
    comments: str = Field(min_length=3, max_length=2000)


class RevokeBody(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class ApprovalOut(BaseModel):
    id: uuid.UUID
    deployment_id: uuid.UUID
    approver_id: uuid.UUID
    approver_role: str
    decision: str
    # the complete binding tuple the approver actually approved (ADR-0008)
    package_id: uuid.UUID
    package_checksum: str
    connection_id: uuid.UUID
    sf_org_id: str
    validation_run_id: uuid.UUID | None
    comments: str | None
    created_at: datetime
    revoked: bool = False
    revoked_by: uuid.UUID | None = None
    revoked_at: datetime | None = None
    revoke_reason: str | None = None


class ComponentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    component_type: str
    full_name: str
    status: str
    problem: str | None


class AttemptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    deployment_id: uuid.UUID
    job_id: uuid.UUID | None
    status: str
    mode: str | None
    sf_deploy_job_id: str | None
    cli_version: str | None
    preflight: dict[str, Any]
    result: dict[str, Any]
    error: dict[str, Any] | None
    started_at: datetime
    finished_at: datetime | None
    components: list[ComponentOut] = []


class DeploymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    package_id: uuid.UUID
    package_checksum: str
    connection_id: uuid.UUID
    sf_org_id: str
    org_type: str
    status: str
    requested_by: uuid.UUID
    validation_run_id: uuid.UUID | None
    test_run_id: uuid.UUID | None
    failure_code: str | None
    failure_detail: Any | None
    notes: str | None
    submitted_at: datetime | None
    decided_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class Blocker(BaseModel):
    code: str
    message: str


class DeploymentDetail(DeploymentOut):
    approval: ApprovalOut | None = None
    attempts: list[AttemptOut] = []
    # DB-derivable reasons execution would currently be refused (the worker re-checks everything, live, at run time)
    blockers: list[Blocker] = []
    job_id: uuid.UUID | None = None

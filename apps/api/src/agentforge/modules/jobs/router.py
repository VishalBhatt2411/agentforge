from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update

from agentforge.core.deps import Ctx, TenantCtx
from agentforge.core.errors import NotFound, PreconditionFailed
from agentforge.db.models import Job, JobEvent
from agentforge.domain.enums import JobStatus
from agentforge.domain.permissions import Permission

router = APIRouter(prefix="/jobs", tags=["jobs"])


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    job_type: str
    status: str
    result: dict[str, Any] | None
    error: dict[str, Any] | None
    attempts: int
    max_attempts: int
    created_at: datetime
    finished_at: datetime | None
    status_url: str | None = None


class JobEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    level: str
    message: str
    data: dict[str, Any]
    created_at: datetime


def _get(ctx: Ctx, job_id: uuid.UUID) -> Job:
    job = ctx.session.execute(select(Job).where(Job.id == job_id)).scalar_one_or_none()
    if job is None:
        raise NotFound("Job not found.", code="JOB_NOT_FOUND")
    return job


def job_out(job: Job) -> JobOut:
    out = JobOut.model_validate(job)
    out.status_url = f"/api/v1/jobs/{job.id}"
    return out


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, ctx: TenantCtx) -> JobOut:
    ctx.require(Permission.READ)
    return job_out(_get(ctx, job_id))


@router.get("/{job_id}/events", response_model=list[JobEventOut])
def get_job_events(job_id: uuid.UUID, ctx: TenantCtx) -> list[JobEvent]:
    ctx.require(Permission.READ)
    _get(ctx, job_id)
    return list(
        ctx.session.execute(
            select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.created_at)
        ).scalars()
    )


@router.post("/{job_id}/cancel", response_model=JobOut)
def cancel_job(job_id: uuid.UUID, ctx: TenantCtx) -> JobOut:
    ctx.require(Permission.GENERATE_RUN)
    job = _get(ctx, job_id)
    # Atomic: a worker may claim the job between the read and the write, so the status is part of the UPDATE.
    cancelled = ctx.session.execute(
        update(Job)
        .where(Job.id == job.id, Job.status == JobStatus.QUEUED)
        .values(status=JobStatus.CANCELLED, finished_at=datetime.now(UTC))
    )
    if cancelled.rowcount != 1:  # type: ignore[attr-defined]
        raise PreconditionFailed("Only queued jobs can be cancelled.", code="JOB_NOT_CANCELLABLE")
    ctx.session.refresh(job)
    return job_out(job)

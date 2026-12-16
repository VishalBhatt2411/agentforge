"""Job enqueue/query. The queue itself lives in the Postgres ``jobs`` table (ADR-0003)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from agentforge.core.config import get_settings
from agentforge.core.logging import request_id_var
from agentforge.db.models import Job, JobEvent
from agentforge.domain.enums import JobType

# Jobs that must never be blindly re-run after a crash: they may have caused remote side effects.
NON_REQUEUEABLE = frozenset(
    {JobType.DEPLOY_EXECUTE, JobType.DEPLOY_VALIDATE, JobType.VALIDATE_CLI, JobType.RUN_TESTS}
)  # DEPLOY_RECONCILE is read-only: safe to requeue


def enqueue(
    session: Session,
    *,
    org_id: uuid.UUID,
    job_type: JobType,
    payload: dict[str, Any],
    created_by: uuid.UUID | None,
    idempotency_key: str | None = None,
    max_attempts: int | None = None,
    delay_seconds: float = 0,
) -> tuple[Job, bool]:
    """Insert a job (transactionally with the caller's state change). Returns ``(job, created)``.

    With an idempotency key, a repeated call returns the original job instead of creating a duplicate.
    """
    values = {
        "organization_id": org_id,
        "job_type": job_type.value,
        "payload": payload,
        "created_by": created_by,
        "idempotency_key": idempotency_key,
        "correlation_id": request_id_var.get(),
        "max_attempts": max_attempts or get_settings().job_default_max_attempts,
        "safe_to_requeue": job_type not in NON_REQUEUEABLE,
        "run_after": datetime.now(UTC) + timedelta(seconds=delay_seconds),
    }
    if idempotency_key is None:
        job = Job(**values)
        session.add(job)
        session.flush()
        return job, True
    stmt = insert(Job).values(**values).on_conflict_do_nothing(constraint="uq_jobs_idem").returning(Job.id)
    new_id = session.execute(stmt).scalar_one_or_none()
    if new_id is not None:
        return session.execute(select(Job).where(Job.id == new_id)).scalar_one(), True
    existing = session.execute(
        select(Job).where(Job.organization_id == org_id, Job.idempotency_key == idempotency_key)
    ).scalar_one()
    return existing, False


def add_event(
    session: Session,
    *,
    org_id: uuid.UUID,
    job_id: uuid.UUID,
    message: str,
    level: str = "info",
    data: dict[str, Any] | None = None,
) -> None:
    session.add(
        JobEvent(organization_id=org_id, job_id=job_id, level=level, message=message, data=data or {})
    )
    session.flush()

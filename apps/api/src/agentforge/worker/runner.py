"""Postgres-backed job runner (ADR-0003).

* Claim = single ``UPDATE … FOR UPDATE SKIP LOCKED`` (safe with many workers).
* Handlers run in a tenant-scoped context; they own their transactions (short ones — never hold one across network calls).
* Crash safety: a heartbeat thread proves liveness; the reaper requeues dead jobs only when ``safe_to_requeue`` is true.
  Deployment/validation/test jobs are never blindly re-run: they are failed with ``LOST_WORKER`` for reconciliation.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
import time
import traceback
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

from agentforge.core.config import get_settings
from agentforge.core.db import TenantSession, scoped_session
from agentforge.core.logging import job_id_var, organization_id_var, redact, request_id_var
from agentforge.db.models import JobEvent
from agentforge.domain.enums import JobType

log = logging.getLogger("agentforge.worker")


class RetryableJobError(Exception):
    """Transient failure: the runner re-queues with backoff (if the job type allows it)."""

    def __init__(self, message: str, *, delay_seconds: float | None = None) -> None:
        super().__init__(message)
        self.delay_seconds = delay_seconds


class PermanentJobError(Exception):
    """Do not retry. ``code`` is surfaced in the job's error payload."""

    def __init__(
        self, message: str, *, code: str = "JOB_FAILED", details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


@dataclass
class JobContext:
    job_id: uuid.UUID
    org_id: uuid.UUID
    user_id: uuid.UUID | None
    job_type: str
    attempt: int
    payload: dict[str, Any]

    @contextmanager
    def scoped(self) -> Iterator[TenantSession]:
        """A short, tenant-scoped transaction (worker DB role, same RLS as the API)."""
        with scoped_session(org_id=self.org_id, user_id=self.user_id, role="worker") as ts:
            yield ts

    def event(self, message: str, *, level: str = "info", data: dict[str, Any] | None = None) -> None:
        with self.scoped() as ts:
            ts.session.add(
                JobEvent(
                    organization_id=self.org_id,
                    job_id=self.job_id,
                    level=level,
                    message=redact(message),
                    data=data or {},
                )
            )


Handler = Callable[[JobContext], dict[str, Any] | None]
_REGISTRY: dict[str, Handler] = {}


def register(job_type: JobType) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        _REGISTRY[job_type.value] = fn
        return fn

    return deco


def load_handlers() -> None:
    from agentforge.worker import handlers  # noqa: F401 - imports register handlers


def worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"


_CLAIM_SQL = text(
    """
    UPDATE jobs SET status = 'running', locked_by = :w, locked_at = now(), heartbeat_at = now(),
                    attempts = attempts + 1, updated_at = now()
    WHERE id = (SELECT id FROM jobs WHERE status = 'queued' AND run_after <= now()
                ORDER BY run_after, created_at FOR UPDATE SKIP LOCKED LIMIT 1)
    RETURNING id, organization_id, job_type, payload, attempts, max_attempts, created_by, correlation_id, safe_to_requeue
    """
)


def claim(wid: str) -> dict[str, Any] | None:
    with scoped_session(org_id=None, user_id=None, role="worker") as ts:
        row = ts.session.execute(_CLAIM_SQL, {"w": wid}).mappings().first()
        return dict(row) if row else None


def _finish(
    job_id: uuid.UUID,
    *,
    status: str,
    result: dict[str, Any] | None = None,
    error: dict[str, Any] | None = None,
    requeue_in: float | None = None,
) -> None:
    with scoped_session(org_id=None, user_id=None, role="worker") as ts:
        if requeue_in is not None:
            ts.session.execute(
                text(
                    "UPDATE jobs SET status='queued', locked_by=NULL, locked_at=NULL, heartbeat_at=NULL, error=CAST(:e AS jsonb), "
                    "run_after = now() + make_interval(secs => :d), updated_at = now() WHERE id = :i"
                ),
                {"i": job_id, "d": requeue_in, "e": _json(error)},
            )
        else:
            ts.session.execute(
                text(
                    "UPDATE jobs SET status=:s, result=CAST(:r AS jsonb), error=CAST(:e AS jsonb), finished_at=now(), "
                    "locked_by=NULL, updated_at=now() WHERE id = :i"
                ),
                {"i": job_id, "s": status, "r": _json(result), "e": _json(error)},
            )


def _json(value: dict[str, Any] | None) -> str | None:
    import json

    return None if value is None else json.dumps(value, default=str)


def reap_stale() -> int:
    """Handle jobs whose worker died. Re-queue only what is safe; fail the rest for reconciliation."""
    timeout = get_settings().job_lock_timeout_seconds
    with scoped_session(org_id=None, user_id=None, role="worker") as ts:
        requeued = ts.session.execute(
            text(
                "UPDATE jobs SET status='queued', locked_by=NULL, locked_at=NULL, heartbeat_at=NULL, updated_at=now() "
                "WHERE status='running' AND heartbeat_at < now() - make_interval(secs => :t) "
                "AND safe_to_requeue AND attempts < max_attempts"
            ),
            {"t": timeout},
        ).rowcount  # type: ignore[attr-defined]
        lost = ts.session.execute(
            text(
                "UPDATE jobs SET status='failed', finished_at=now(), locked_by=NULL, updated_at=now(), "
                "error = jsonb_build_object('code','LOST_WORKER','message','The worker stopped before the job finished.',"
                "'needs_reconciliation', NOT safe_to_requeue) "
                "WHERE status='running' AND heartbeat_at < now() - make_interval(secs => :t) "
                "RETURNING id, organization_id, job_type, payload, created_by"
            ),
            {"t": timeout},
        ).all()
        failed = len(lost)
        # A deploy whose worker died may already be running in Salesforce: settle it by ASKING Salesforce (ADR-0016).
        # (The reconcile handler is a no-op unless the deployment is really still 'deploying'; the reaper has no tenant scope.)
        for job in lost:
            if job.job_type != JobType.DEPLOY_EXECUTE.value or not job.payload.get("deployment_id"):
                continue
            ts.session.execute(
                text(
                    "INSERT INTO jobs (organization_id, job_type, payload, created_by, idempotency_key) "
                    "VALUES (:o, :t, jsonb_build_object('deployment_id', CAST(:d AS text), 'polls', 0), :u, :k) "
                    "ON CONFLICT (organization_id, idempotency_key) DO NOTHING"
                ),
                {
                    "o": job.organization_id,
                    "t": JobType.DEPLOY_RECONCILE.value,
                    "d": str(job.payload["deployment_id"]),
                    "u": job.created_by,
                    "k": f"reconcile-lost:{job.id}",
                },
            )
    if requeued or failed:
        log.warning("reaped stale jobs", extra={"extra_fields": {"requeued": requeued, "failed": failed}})
    return int(requeued) + int(failed)


def _heartbeat(job_id: uuid.UUID, stop: threading.Event, interval: float = 30.0) -> None:
    while not stop.wait(interval):
        try:
            with scoped_session(org_id=None, user_id=None, role="worker") as ts:
                ts.session.execute(
                    text("UPDATE jobs SET heartbeat_at = now() WHERE id = :i AND status = 'running'"),
                    {"i": job_id},
                )
        except Exception:
            log.warning("heartbeat failed")


def execute(claimed: dict[str, Any]) -> None:
    job_id: uuid.UUID = claimed["id"]
    org_id: uuid.UUID = claimed["organization_id"]
    ctx = JobContext(
        job_id=job_id,
        org_id=org_id,
        user_id=claimed["created_by"],
        job_type=claimed["job_type"],
        attempt=claimed["attempts"],
        payload=claimed["payload"] or {},
    )
    job_id_var.set(str(job_id))
    organization_id_var.set(str(org_id))
    request_id_var.set(claimed.get("correlation_id"))
    handler = _REGISTRY.get(claimed["job_type"])
    if handler is None:
        _finish(
            job_id,
            status="failed",
            error={"code": "NO_HANDLER", "message": f"No handler for {claimed['job_type']}"},
        )
        return
    stop = threading.Event()
    hb = threading.Thread(target=_heartbeat, args=(job_id, stop), daemon=True)
    hb.start()
    try:
        result = handler(ctx) or {}
        _finish(job_id, status="completed", result=result)
        log.info("job completed", extra={"extra_fields": {"job_type": claimed["job_type"]}})
    except PermanentJobError as exc:
        _finish(
            job_id,
            status="failed",
            error={"code": exc.code, "message": redact(str(exc)), "details": exc.details},
        )
        log.warning("job failed permanently: %s", exc.code)
    except RetryableJobError as exc:
        _retry_or_fail(claimed, str(exc), exc.delay_seconds)
    except Exception as exc:
        log.error("job crashed: %s", redact("".join(traceback.format_exception_only(type(exc), exc)).strip()))
        _retry_or_fail(claimed, f"{type(exc).__name__}: {exc}", None)
    finally:
        stop.set()
        job_id_var.set(None)


def _retry_or_fail(claimed: dict[str, Any], message: str, delay: float | None) -> None:
    attempts, maximum = claimed["attempts"], claimed["max_attempts"]
    err = {"code": "JOB_ERROR", "message": redact(message), "attempt": attempts}
    if claimed["safe_to_requeue"] and attempts < maximum:
        _finish(
            claimed["id"],
            status="queued",
            error=err,
            requeue_in=delay if delay is not None else min(2**attempts * 2, 120),
        )
    else:
        _finish(
            claimed["id"],
            status="failed",
            error={**err, "needs_reconciliation": not claimed["safe_to_requeue"]},
        )


def run_once(wid: str | None = None) -> bool:
    """Claim and execute at most one job. Returns True if a job was processed."""
    load_handlers()
    claimed = claim(wid or worker_id())
    if claimed is None:
        return False
    execute(claimed)
    return True


def run_forever(stop: threading.Event | None = None) -> None:
    load_handlers()
    settings = get_settings()
    wid = worker_id()
    stop = stop or threading.Event()
    last_reap = 0.0
    log.info("worker started", extra={"extra_fields": {"worker": wid}})
    while not stop.is_set():
        if time.monotonic() - last_reap > 60:
            reap_stale()
            last_reap = time.monotonic()
        try:
            if not run_once(wid):
                stop.wait(settings.job_poll_interval_seconds)
        except Exception:
            log.exception("worker loop error")
            stop.wait(5)

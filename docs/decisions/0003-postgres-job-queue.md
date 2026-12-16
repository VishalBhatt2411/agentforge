# ADR-0003: Postgres-backed durable job queue instead of Celery + Redis

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Docs specify Celery + Redis. Redis/Docker are not available in the authoring environment, jobs already need durable state/idempotency in Postgres (Doc 2 §8.2), and adding a broker adds an operational dependency and a second source of truth.

## Decision
Implement the queue in Postgres (FOR UPDATE SKIP LOCKED, heartbeat, run_after backoff, idempotency keys) behind a JobQueue port. Handlers are registered by job_type; deployment jobs are never blindly requeued.

## Consequences
One fewer infrastructure component; transactional enqueue (job + state change commit atomically). Throughput is bounded by Postgres (ample for this workload). A Celery/SQS adapter can be added behind the port without touching services.

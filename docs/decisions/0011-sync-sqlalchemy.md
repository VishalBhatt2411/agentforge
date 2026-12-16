# ADR-0011: Synchronous SQLAlchemy 2 + psycopg 3

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
RLS correctness depends on transaction-scoped GUCs; async adds pooling/context pitfalls. Workload is IO-bound but modest.

## Decision
Use sync Session per request/job with set_config(..., true); FastAPI runs sync endpoints in its threadpool; httpx sync clients for Salesforce; long work is in the worker.

## Consequences
Simpler, safer. Can be revisited if profiling shows need.

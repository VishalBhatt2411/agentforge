# ADR-0008: Approval binding and worker re-verification (Doc 1, strict)

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Owner mandates Doc 1 semantics: approval is for one deployment ID, one target org ID, one artifact checksum; any change invalidates; worker re-checks immediately before execution.

## Decision
Approvals are immutable rows storing the full binding tuple; revocation is a separate append-only record. Packages are immutable and content-addressed. The worker runs the pre-flight list in ARCHITECTURE §9 inside the same transaction that moves the deployment to deploying (row lock on the deployment) and aborts safely otherwise. A unique partial index guarantees at most one active attempt per deployment.

## Consequences
Slightly more tables than Doc 2, but a complete, testable evidence trail.

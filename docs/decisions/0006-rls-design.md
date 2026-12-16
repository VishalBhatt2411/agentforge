# ADR-0006: Row-Level Security design and split database roles

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Tenant isolation must hold even if application code has a bug (Doc 1/2). Some flows legitimately cross tenants (login, org creation, workers).

## Decision
FORCE RLS on all tenant tables with policies keyed on transaction-local GUCs app.current_org / app.current_user. App and worker roles are NOBYPASSRLS and non-owners. Cross-tenant bootstrap is done only by SECURITY DEFINER functions (af_upsert_user, af_create_organization, af_accept_invitations) with fixed search_path. The jobs table gets an extra worker-role policy to claim work; handlers then run in a tenant-scoped transaction. Composite (organization_id, id) FKs prevent cross-tenant parent/child links. audit_events/approvals/approval_revocations are append-only via triggers.

## Consequences
Tests must run as the non-privileged roles and prove cross-tenant reads/writes fail (mandatory gate).

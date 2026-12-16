# ADR-0001: Source precedence and reconciliation of Doc 1 / Doc 2 / owner overrides

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Two source blueprints overlap and conflict (roles, approval binding, schema depth, timeline, sandbox-only scope). The product owner issued three binding overrides: support Sandbox + Developer Edition + Production; use Doc 2's six roles; implement approval binding strictly per Doc 1.

## Decision
Precedence: owner overrides > ADRs > Doc 2 §8 > Doc 1 > Doc 2 §1-7 > code samples. Roles = Doc 2 six roles; Doc 1's 'Deployment Approver' becomes the permission `deployments.approve` (OWNER, ADMIN). Schema = Doc 1's richer table set merged with Doc 2's `jobs` table. Doc 1's Week-1 Salesforce lifecycle spike is kept as a gating activity (see IMPLEMENTATION_PLAN M0). API statuses use Doc 2 §8.3 values, extended where Doc 1 requires (see ARCHITECTURE §9).

## Consequences
Single reconciled definition lives in docs/PRODUCT.md. Doc 2's approvals table (no checksum) is replaced by a checksum/org-bound immutable table.

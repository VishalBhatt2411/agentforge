# ADR-0002: Org environments and production safeguards

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Owner override requires Sandbox, Developer Edition and Production. Both docs forbade production deployment as the main risk control, so that control must be replaced by equivalent safeguards.

## Decision
Environment type is **derived from the org** after OAuth (Organization.IsSandbox / OrganizationType), never trusted from the client; a mismatch with the declared type aborts the connection. Production deploys require ALL of: tenant policy production_deployments_enabled (OWNER-only, audited, default OFF); connection deploy_enabled flag (OWNER-only via POLICY_MANAGE for production connections, default OFF; enabling also requires the tenant policy to be on); successful check-only validation (sf project deploy validate) of the exact package checksum against that org within a freshness window (default 72h, tenant-configurable, hard max 9 days to stay inside Salesforce's quick-deploy window); agent tests passed for the same checksum in a non-production org (tests can mutate data, so they never run in production); approver != requester (self-approval is never allowed for production); approval bound per ADR-0008. Execution uses sf project deploy quick with the validated job id so exactly what was validated is deployed. Agent activation is out of scope everywhere.

## Consequences
More moving parts than sandbox-only, but each safeguard is a pure domain rule with unit tests. Production remains opt-in per tenant and per connection.

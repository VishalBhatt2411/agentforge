# ADR-0010: Template verification gate

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Agent Script syntax and bundle metadata could not be verified against official docs during authoring (docs host returned 403 to automated fetch). Docs forbid fabricating syntax.

## Decision
Every template manifest has verification: unverified | cli_verified (+ verified_with: sf CLI version, API version, date). The generator may render unverified templates, but validation marks the package 'unverified' and deployment is blocked until sf agent validate authoring-bundle and sf project deploy validate succeed for that template version in an eligible org; the successful run flips the template version to cli_verified (admin action, audited).

## Consequences
Honest handling of uncertainty; first real-org run is an explicit milestone task.

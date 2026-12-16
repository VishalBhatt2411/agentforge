# ADR-0007: Canonical Salesforce-neutral agent spec and per-API-version adapters

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Salesforce metadata/terminology changes between releases (topic vs subagent; v67 vs v68 models).

## Decision
Application logic works on a versioned canonical spec (schema_version, agent_components, actions, guardrails, assumptions, unresolved_questions). Only the template adapter layer maps to Salesforce metadata. Adapters are keyed by API-version family; unsupported/mismatched orgs are blocked with an actionable error.

## Consequences
New Salesforce releases mean new templates/adapters, not rewrites.

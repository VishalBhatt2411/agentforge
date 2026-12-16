# ADR-0009: AI provider port with an offline deterministic provider

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Model/provider is an open decision; CI and offline dev must not need an API key; outputs must be reproducible and auditable.

## Decision
LLMProvider port (generate_structured). AnthropicProvider (forced tool-use for structured output, configurable model) and HeuristicProvider (deterministic rule-based extraction for the reference use case; used in tests and offline demos, clearly flagged in UI as 'offline'). Prompts are versioned files with fixtures; ai_calls stores provider/model/prompt-version/input+output hashes.

## Consequences
Quality of Stage 1/2 depends on the chosen live model; evaluation suite (fixtures incl. prompt-injection) gates prompt changes.

# ADR-0005: Envelope encryption for Salesforce tokens via KeyProvider port

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Tokens must be encrypted at rest with rotation support; cloud/KMS is undecided.

## Decision
Per-record data key (AES-256-GCM) wrapped by a KeyProvider. LocalKeyProvider (master key from env) for dev/test; AwsKmsKeyProvider adapter planned for cloud. AAD binds ciphertext to the connection id. Envelope carries key id + version for rotation; re-wrap job rewraps without touching plaintext tokens.

## Consequences
Local provider is explicitly not for production (startup warning + readiness flag).

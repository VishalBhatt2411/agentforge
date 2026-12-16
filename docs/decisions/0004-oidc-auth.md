# ADR-0004: OIDC authentication with a locked-down local dev mode

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Doc 2 mandates an OIDC provider; no IdP is chosen. Local development and tests need tokens without an IdP.

## Decision
Validate RS256/ES256 JWTs via issuer JWKS (cached, rotation-aware; audience, issuer, expiry, nbf). Provider-agnostic (Keycloak default for local, Entra/Okta/Auth0 supported). HS256 dev tokens accepted only when ENVIRONMENT=local and DEV_AUTH_ENABLED=true; settings validation refuses any other combination at startup.

## Consequences
IdP choice stays an open owner decision but is configuration-only.

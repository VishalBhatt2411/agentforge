# ADR-0012: OAuth callback handled by the web app and POSTed to the API

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Doc specifies GET /salesforce/oauth/callback, but a browser redirect carries no bearer token or tenant header, forcing an unauthenticated tenant-crossing endpoint.

## Decision
Salesforce redirects to the web app (/salesforce/callback). The page POSTs {code,state} to the authenticated API. state is single-use, hashed at rest, bound to user + org + client + declared environment + PKCE verifier, expires in 10 minutes.

## Consequences
Removes the only unauthenticated, state-dependent write path.

# ADR-0013: Frontend stack and design system

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Doc 2 specifies Next.js + React + TypeScript + Tailwind.

## Decision
Next.js App Router, TypeScript strict, Tailwind with a small in-repo design system (tokens, accessible primitives), TanStack Query, generated OpenAPI types, oidc-client-ts. Environment/Production badges and approval dialogs are first-class components.

## Consequences
UI is a thin client; all authorization stays in the API.

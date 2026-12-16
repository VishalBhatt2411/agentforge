# Dependencies (one-line justification each — CLAUDE.md §5)

## API (`apps/api/pyproject.toml`)
| Package | Why |
|---|---|
| fastapi, uvicorn[standard] | HTTP API framework and ASGI server; OpenAPI generation feeds the typed web client |
| pydantic[email], pydantic-settings | Validation of every external boundary; 12-factor settings with fail-fast checks |
| sqlalchemy (2.x), psycopg[binary] 3 | Sync ORM + driver (ADR-0011); RLS needs per-transaction GUCs which sync sessions make simple and safe |
| alembic | Versioned schema migrations (RLS, triggers, roles are migrations, never edited once applied) |
| httpx | Salesforce REST/OAuth client with a mockable transport seam (`set_transport`) |
| pyjwt[crypto] | OIDC JWKS verification and local-only HS256 dev tokens (ADR-0004) |
| cryptography | AES-256-GCM envelope encryption for Salesforce tokens (ADR-0005) |
| jinja2 | Sandboxed, versioned templates that produce Salesforce metadata (the LLM never writes files) |
| jsonschema | Template input schemas and LLM-output validation |
| pyyaml | Agent-test spec YAML (safe_dump only) and template manifests (safe_load only) |
| python-multipart | Requirement document upload |
| anthropic | Production LLM provider behind the `LlmProvider` port (ADR-0009); not imported by the offline provider |
| pytest, pytest-cov | Test runner and coverage gate |
| ruff, mypy, types-pyyaml, types-jsonschema | Lint/format and strict typing gate |

## Web (`apps/web/package.json`)
See `apps/web/DEPENDENCIES.md` (maintained next to the lockfile). Known: `npm audit` reports 2 findings in the PostCSS copy bundled with `next@15` (fix requires `next@16`; accepted, revisit).

## External tools
| Tool | Why | Verified |
|---|---|---|
| Salesforce CLI `sf` 2.152.14 | Agent validation, check-only deploy, quick deploy, agent tests (allow-listed builders only, ADR-0015) | flags verified against `--help` |
| PostgreSQL 16 | System of record, RLS, durable job queue (ADR-0003/0006) | tested on a private 16 cluster |

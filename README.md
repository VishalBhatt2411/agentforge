# AgentForge — the Agentforce Implementation Factory

A multi-tenant SaaS for Salesforce consulting partners. It turns a client's business requirement into a **reviewed, validated,
tested Agentforce implementation package** and orchestrates a **human-approved, checksum-bound deployment** to the client's org
(Sandbox, Developer Edition or Production).

> **AI proposes → deterministic software validates → humans authorize → an isolated worker executes.**

Start with [`CLAUDE.md`](CLAUDE.md) (engineering constitution), then [`docs/PROGRESS.md`](docs/PROGRESS.md) (current status, what is
verified vs unverified), [`docs/PRODUCT.md`](docs/PRODUCT.md), [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and
[`docs/decisions/`](docs/decisions) (ADRs).

## Layout
```
apps/api            FastAPI + SQLAlchemy 2 + Alembic API and the Postgres-backed job worker
apps/web            Next.js 15 web app (talks to the API only through a server-side proxy)
template-library/   Versioned Jinja2 template families that produce Salesforce DX packages
docs/               Product, architecture, plan, ADRs, progress log, traceability, source documents
scripts/            setup / check / seed / dev-db (PowerShell)
infra/              docker-compose (unverified — no Docker on the authoring machine)
```

## Quick start (Windows PowerShell, from the repo root)
```powershell
scripts/setup.ps1            # venv outside OneDrive + API deps (+ web deps if apps/web exists)
scripts/dev-db.ps1           # private throw-away PostgreSQL 16 on 127.0.0.1:5544 (no Docker)
scripts/seed.ps1 -Demo       # migrate, sync template registry, create the "Demo Partners" tenant (one user per role)
```
Run the API and worker (from `apps/api`, venv active, `.env` copied from `.env.example` with `DEV_AUTH_ENABLED=true`):
```powershell
uvicorn agentforge.main:app --reload     # http://localhost:8000/docs
python -m agentforge.worker                               # background jobs (discovery, AI, generation, validation, deploy)
python scripts/dev_token.py owner@demo.example.com        # dev bearer token for curl (ENVIRONMENT=local only)
```
> Windows: keep `STORAGE_LOCAL_ROOT` short (e.g. `C:\afdata`); long paths can exceed MAX_PATH during package generation.

Web: see [`apps/web/README.md`](apps/web/README.md).

## Quality gate
```powershell
scripts/check.ps1            # ruff + mypy --strict + pytest (api), lint + typecheck + test + build (web)
```
Coverage gate ≥ 85% on `domain/` and `modules/`; every feature ships negative authorization and tenant-isolation tests;
RLS is tested as the non-privileged role under two tenant contexts.

## Safety model in one paragraph
Tenant isolation is enforced twice (application authorization **and** forced PostgreSQL RLS). Salesforce tokens are envelope-encrypted
and never leave the backend. The LLM only produces schema-validated structured values; versioned templates produce files. CLI
commands come from one allow-listed builder and run in per-job isolated workspaces. A deployment needs an approval bound to
exactly one deployment id, one target org id and one package checksum; the worker re-verifies everything — live — immediately
before executing, and never auto-retries. Production additionally needs tenant policy, a deploy-enabled connection, a fresh
check-only validation of the exact package, passing agent tests in a non-production org, and an independent approver. Agents are
never activated automatically.

## Status and honesty
Everything Salesforce-facing is tested against an in-repo fake; **nothing has been run against a live org yet** (milestone M10).
See the "Verified vs unverified" table in `docs/PROGRESS.md` before relying on any Salesforce behaviour.

"""Shared fixtures. DB tests run against a throw-away database on the private cluster (scripts/dev-db.ps1)."""

from __future__ import annotations

import base64
import os
import shutil
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import psycopg
import pytest
from alembic import command
from alembic.config import Config

if TYPE_CHECKING:
    from .api_helpers import Api
    from .fakes.cli import FakeCli
    from .fakes.salesforce import FakeSalesforce

ADMIN_DSN = os.environ.get("TEST_DB_ADMIN_DSN", "postgresql://postgres@127.0.0.1:5544/postgres")
API_ROOT = Path(__file__).resolve().parents[1]

# Environment must be fixed before agentforge settings are first read.
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("MASTER_KEY", base64.b64encode(b"k" * 32).decode())
os.environ.setdefault("LLM_PROVIDER", "heuristic")
os.environ.setdefault("SALESFORCE_CLIENT_ID", "test-client-id")
os.environ.setdefault("SALESFORCE_CLIENT_SECRET", "test-client-secret")
os.environ.setdefault("SALESFORCE_REDIRECT_URI", "http://localhost:3000/salesforce/callback")


def _dsn_to_sqla(dsn: str) -> str:
    return dsn.replace("postgresql://", "postgresql+psycopg://", 1)


@pytest.fixture(scope="session")
def database_name() -> Iterator[str]:
    name = f"agentforge_test_{uuid.uuid4().hex[:10]}"
    try:
        admin = psycopg.connect(ADMIN_DSN, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError as exc:  # pragma: no cover
        pytest.skip(f"PostgreSQL test cluster not reachable ({exc}); run scripts/dev-db.ps1")
    admin.execute(f'CREATE DATABASE "{name}"')
    base = ADMIN_DSN.rsplit("/", 1)[0]
    owner_url = _dsn_to_sqla(f"{base}/{name}")
    os.environ["MIGRATION_DATABASE_URL"] = owner_url
    cfg = Config(str(API_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_ROOT / "src" / "agentforge" / "migrations"))
    command.upgrade(cfg, "head")
    # The ``templates`` table is global (never truncated between tests): register the library once per database.
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from agentforge.templates.registry import sync_registry

    engine = create_engine(owner_url)
    with Session(engine) as session, session.begin():
        sync_registry(session)
    engine.dispose()
    # Provision LOGIN for the two least-privilege roles (cluster-global; idempotent).
    admin.execute("ALTER ROLE agentforge_app LOGIN PASSWORD 'agentforge_app'")
    admin.execute("ALTER ROLE agentforge_worker LOGIN PASSWORD 'agentforge_worker'")
    host = base.split("@", 1)[1]
    os.environ["DATABASE_URL"] = f"postgresql+psycopg://agentforge_app:agentforge_app@{host}/{name}"
    os.environ["WORKER_DATABASE_URL"] = (
        f"postgresql+psycopg://agentforge_worker:agentforge_worker@{host}/{name}"
    )
    from agentforge.core.config import reset_settings_cache
    from agentforge.core.db import dispose_engines

    reset_settings_cache()
    dispose_engines()
    yield name
    dispose_engines()
    admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    admin.close()


@pytest.fixture(scope="session")
def storage_root() -> Iterator[str]:
    root = tempfile.mkdtemp(prefix="agentforge-storage-")
    os.environ["STORAGE_LOCAL_ROOT"] = root
    from agentforge.core.config import reset_settings_cache

    reset_settings_cache()
    yield root
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture(scope="session")
def owner_dsn(database_name: str) -> str:
    """Superuser connection to the test database (used only to inspect/arrange; never by app code)."""
    base = ADMIN_DSN.rsplit("/", 1)[0]
    return f"{base}/{database_name}"


@pytest.fixture
def owner(owner_dsn: str) -> Iterator[psycopg.Connection]:
    conn = psycopg.connect(owner_dsn, autocommit=True)
    yield conn
    conn.close()


@pytest.fixture(autouse=True)
def _clean_between_tests(request: pytest.FixtureRequest) -> Iterator[None]:
    """Truncate tenant data after each DB test so tests are independent."""
    yield
    if (
        "database_name" not in request.fixturenames
        and "db" not in request.fixturenames
        and "client" not in request.fixturenames
    ):
        return
    dsn = os.environ.get("MIGRATION_DATABASE_URL", "").replace("postgresql+psycopg://", "postgresql://", 1)
    if not dsn:
        return
    with psycopg.connect(dsn, autocommit=True) as conn:
        # Triggers (append-only etc.) are bypassed for test cleanup only, as superuser.
        conn.execute("SET session_replication_role = replica")
        conn.execute(
            "TRUNCATE audit_events, approval_revocations, approvals, deployment_components, deployment_attempts, "
            "deployments, test_runs, test_cases, validation_runs, artifacts, packages, generation_runs, ai_calls, "
            "agent_specs, requirements, projects, org_inventory_snapshots, oauth_states, sf_connections, clients, "
            "job_events, jobs, invitations, memberships, organizations, users RESTART IDENTITY CASCADE"
        )


@pytest.fixture
def db(database_name: str) -> str:
    return database_name


@pytest.fixture
def api(database_name: str, storage_root: str) -> Iterator[Api]:
    from fastapi.testclient import TestClient

    from agentforge.core.security import set_verifier
    from agentforge.main import create_app

    from .api_helpers import Api, StubVerifier

    set_verifier(StubVerifier())
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        yield Api(client)
    set_verifier(None)


@pytest.fixture
def sf() -> Iterator[FakeSalesforce]:
    from agentforge.integrations.salesforce import http as sf_http

    from .fakes.salesforce import FakeSalesforce

    fake = FakeSalesforce()
    sf_http.set_transport(fake.transport(), sleep=lambda _s: None)
    yield fake
    sf_http.set_transport(None)


@pytest.fixture
def cli() -> Iterator[FakeCli]:
    from agentforge.integrations.salesforce import cli as sf_cli

    from .fakes.cli import FakeCli

    fake = FakeCli()
    sf_cli.set_runner(fake)
    yield fake
    sf_cli.set_runner(None)

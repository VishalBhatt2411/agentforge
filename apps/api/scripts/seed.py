"""Prepare a local database: migrate, register the template library, optionally create a demo tenant.

Usage (from apps/api, venv active, dev DB running — see scripts/dev-db.ps1):
    python scripts/seed.py                 # migrate + sync template registry
    python scripts/seed.py --demo          # ... and create a demo organization with one user per role

The demo users are placeholders for LOCAL use with dev auth only (ENVIRONMENT=local). Nothing here is a credential.
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from agentforge.core.config import get_settings
from agentforge.core.db import scoped_session
from agentforge.templates.registry import sync_registry


def say(message: str) -> None:  # alembic reconfigures logging, so write to stdout directly
    sys.stdout.write(message + "\n")


API_ROOT = Path(__file__).resolve().parents[1]
DEMO_ORG = "Demo Partners"
DEMO_USERS = {
    "OWNER": "owner@demo.example.com",
    "ADMIN": "admin@demo.example.com",
    "ARCHITECT": "architect@demo.example.com",
    "DEVELOPER": "developer@demo.example.com",
    "QA": "qa@demo.example.com",
    "VIEWER": "viewer@demo.example.com",
}


def migrate() -> None:
    cfg = Config(str(API_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_ROOT / "src" / "agentforge" / "migrations"))
    command.upgrade(cfg, "head")
    say("database migrated to head")


def provision_roles() -> None:
    """Give the two least-privilege roles a LOGIN password from the environment (containers / shared dev DBs).

    The migration creates the roles NOLOGIN; this is the only place a password is ever set, and only from env vars.
    """
    url = get_settings().migration_database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    wanted = {
        "agentforge_app": os.environ.get("APP_DB_PASSWORD"),
        "agentforge_worker": os.environ.get("WORKER_DB_PASSWORD"),
    }
    with psycopg.connect(url, autocommit=True) as conn:
        for role, password in wanted.items():
            if password:
                conn.execute(
                    sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(password)
                    )
                )
                say(f"role {role} can log in (password from environment)")


def sync_templates() -> None:
    engine = create_engine(
        get_settings().migration_database_url
    )  # owner role: app roles may only SELECT templates
    with Session(engine) as session, session.begin():
        changed = sync_registry(session)
    engine.dispose()
    say(f"template registry synced ({len(changed)} new/changed)")


def seed_demo() -> None:
    settings = get_settings()
    if settings.environment != "local":
        raise SystemExit("Refusing to seed demo users outside ENVIRONMENT=local.")
    ids: dict[str, uuid.UUID] = {}
    for role, email in DEMO_USERS.items():
        with scoped_session(org_id=None, user_id=None) as ts:
            uid = ts.session.execute(
                text("SELECT af_upsert_user(:s, :e, :n)"),
                {"s": f"dev|{email}", "e": email, "n": f"Demo {role.title()}"},
            ).scalar_one()
        ids[role] = uuid.UUID(str(uid))
    with scoped_session(org_id=None, user_id=ids["OWNER"]) as ts:
        existing = ts.session.execute(
            text("SELECT id FROM organizations WHERE slug = 'demo-partners'")
        ).scalar_one_or_none()
        if existing is None:
            existing = ts.session.execute(
                text("SELECT af_create_organization(:u, :n, 'demo-partners')"),
                {"u": ids["OWNER"], "n": DEMO_ORG},
            ).scalar_one()
    org_id = uuid.UUID(str(existing))
    with scoped_session(org_id=org_id, user_id=ids["OWNER"]) as ts:
        for role, uid in ids.items():
            if role == "OWNER":
                continue
            ts.session.execute(
                text(
                    "INSERT INTO memberships (organization_id, user_id, role, status) VALUES (:o, :u, :r, 'active') "
                    "ON CONFLICT (organization_id, user_id) DO NOTHING"
                ),
                {"o": org_id, "u": uid, "r": role},
            )
    say(
        f"demo organization {DEMO_ORG} ready (id {org_id}); sign in with dev login as any of: "
        + ", ".join(DEMO_USERS.values())
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--demo", action="store_true", help="also create the demo organization and users")
    args = ap.parse_args()
    migrate()
    provision_roles()
    sync_templates()
    if args.demo:
        seed_demo()


if __name__ == "__main__":
    main()

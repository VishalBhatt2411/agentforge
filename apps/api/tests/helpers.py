"""Test helpers that create tenants/users through the same least-privilege paths the application uses."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import text

from agentforge.core.db import scoped_session


@dataclass(frozen=True)
class Tenant:
    org_id: uuid.UUID
    owner_id: uuid.UUID


def make_user(email: str | None = None) -> uuid.UUID:
    email = email or f"{uuid.uuid4().hex[:8]}@example.test"
    with scoped_session(org_id=None, user_id=None) as ts:
        uid = ts.session.execute(
            text("SELECT af_upsert_user(:s, :e, :n)"),
            {"s": f"sub-{uuid.uuid4().hex}", "e": email, "n": "Test User"},
        ).scalar_one()
    return uuid.UUID(str(uid))


def make_tenant(name: str = "Acme Partners") -> Tenant:
    owner = make_user()
    slug = f"{name.lower().replace(' ', '-')}-{uuid.uuid4().hex[:6]}"
    with scoped_session(org_id=None, user_id=owner) as ts:
        org = ts.session.execute(
            text("SELECT af_create_organization(:u, :n, :s)"), {"u": owner, "n": name, "s": slug}
        ).scalar_one()
    return Tenant(uuid.UUID(str(org)), owner)

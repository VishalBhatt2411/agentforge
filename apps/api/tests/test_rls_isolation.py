"""Mandatory gate (ADR-0006): prove cross-tenant access is denied *by the database*, as the non-privileged roles."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from agentforge.core.db import scoped_session

from .helpers import Tenant, make_tenant, make_user

pytestmark = pytest.mark.db


def _insert_client(ts, org: uuid.UUID, name: str) -> uuid.UUID:
    return ts.session.execute(
        text("INSERT INTO clients (organization_id, name) VALUES (:o, :n) RETURNING id"),
        {"o": org, "n": name},
    ).scalar_one()


@pytest.fixture
def two_tenants(database_name: str) -> tuple[Tenant, Tenant]:
    return make_tenant("Tenant A"), make_tenant("Tenant B")


def test_app_role_is_not_privileged(database_name: str) -> None:
    with scoped_session(org_id=None, user_id=None) as ts:
        row = ts.session.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).one()
        assert row == (False, False)
        assert ts.session.execute(text("SELECT current_user")).scalar_one() == "agentforge_app"


def test_tenant_a_cannot_read_tenant_b_rows(two_tenants: tuple[Tenant, Tenant]) -> None:
    a, b = two_tenants
    with scoped_session(org_id=a.org_id, user_id=a.owner_id) as ts:
        _insert_client(ts, a.org_id, "A-client")
    with scoped_session(org_id=b.org_id, user_id=b.owner_id) as ts:
        b_client = _insert_client(ts, b.org_id, "B-client")

    with scoped_session(org_id=a.org_id, user_id=a.owner_id) as ts:
        names = {r[0] for r in ts.session.execute(text("SELECT name FROM clients"))}
        assert names == {"A-client"}
        # Even with the exact primary key of B's row, A sees nothing.
        assert (
            ts.session.execute(
                text("SELECT count(*) FROM clients WHERE id = :i"), {"i": b_client}
            ).scalar_one()
            == 0
        )


def test_tenant_a_cannot_write_into_tenant_b(two_tenants: tuple[Tenant, Tenant]) -> None:
    a, b = two_tenants
    with (
        pytest.raises((ProgrammingError, DBAPIError)),
        scoped_session(org_id=a.org_id, user_id=a.owner_id) as ts,
    ):
        _insert_client(ts, b.org_id, "smuggled")  # WITH CHECK violation


def test_tenant_a_cannot_update_or_delete_b(two_tenants: tuple[Tenant, Tenant]) -> None:
    a, b = two_tenants
    with scoped_session(org_id=b.org_id, user_id=b.owner_id) as ts:
        _insert_client(ts, b.org_id, "B-keep")
    with scoped_session(org_id=a.org_id, user_id=a.owner_id) as ts:
        assert ts.session.execute(text("UPDATE clients SET name = 'pwned'")).rowcount == 0
        assert ts.session.execute(text("DELETE FROM clients")).rowcount == 0
    with scoped_session(org_id=b.org_id, user_id=b.owner_id) as ts:
        assert ts.session.execute(text("SELECT name FROM clients")).scalar_one() == "B-keep"


def test_no_context_fails_closed(two_tenants: tuple[Tenant, Tenant]) -> None:
    a, _ = two_tenants
    with scoped_session(org_id=a.org_id, user_id=a.owner_id) as ts:
        _insert_client(ts, a.org_id, "A-client")
    with scoped_session(org_id=None, user_id=None) as ts:
        assert ts.session.execute(text("SELECT count(*) FROM clients")).scalar_one() == 0
        assert ts.session.execute(text("SELECT count(*) FROM organizations")).scalar_one() == 0
        assert ts.session.execute(text("SELECT count(*) FROM audit_events")).scalar_one() == 0


def test_context_is_transaction_local(two_tenants: tuple[Tenant, Tenant]) -> None:
    a, _ = two_tenants
    with scoped_session(org_id=a.org_id, user_id=a.owner_id) as ts:
        _insert_client(ts, a.org_id, "A-client")
        ts.session.commit()  # raw commit drops the transaction-local GUC => fail closed
        assert ts.session.execute(text("SELECT count(*) FROM clients")).scalar_one() == 0
        ts.commit()  # TenantSession.commit re-applies the context
        assert ts.session.execute(text("SELECT count(*) FROM clients")).scalar_one() == 1


def test_users_and_memberships_visibility(two_tenants: tuple[Tenant, Tenant]) -> None:
    a, b = two_tenants
    with scoped_session(org_id=a.org_id, user_id=a.owner_id) as ts:
        ids = {r[0] for r in ts.session.execute(text("SELECT id FROM users"))}
        assert a.owner_id in ids and b.owner_id not in ids
        orgs = {r[0] for r in ts.session.execute(text("SELECT id FROM organizations"))}
        assert orgs == {a.org_id}
        members = {r[0] for r in ts.session.execute(text("SELECT user_id FROM memberships"))}
        assert members == {a.owner_id}


def test_cannot_self_join_an_organization(two_tenants: tuple[Tenant, Tenant]) -> None:
    """A user must not be able to insert themselves as OWNER of someone else's tenant."""
    a, b = two_tenants
    with (
        pytest.raises((ProgrammingError, DBAPIError)),
        scoped_session(org_id=a.org_id, user_id=a.owner_id) as ts,
    ):
        ts.session.execute(
            text("INSERT INTO memberships (organization_id, user_id, role) VALUES (:o, :u, 'OWNER')"),
            {"o": b.org_id, "u": a.owner_id},
        )


def test_app_cannot_create_org_or_user_directly(database_name: str) -> None:
    u = make_user()
    with pytest.raises((ProgrammingError, DBAPIError)), scoped_session(org_id=None, user_id=u) as ts:
        ts.session.execute(text("INSERT INTO organizations (name, slug) VALUES ('x', 'xx-direct')"))
    with pytest.raises((ProgrammingError, DBAPIError)), scoped_session(org_id=None, user_id=u) as ts:
        ts.session.execute(text("INSERT INTO users (auth_subject, email) VALUES ('s', 'e@x.test')"))


def test_create_organization_requires_matching_user(database_name: str) -> None:
    u1, u2 = make_user(), make_user()
    with pytest.raises((ProgrammingError, DBAPIError)), scoped_session(org_id=None, user_id=u1) as ts:
        ts.session.execute(
            text("SELECT af_create_organization(:u, 'Evil', 'evil-org-1')"), {"u": u2}
        )  # impersonation attempt


def test_composite_fk_blocks_cross_tenant_parent(two_tenants: tuple[Tenant, Tenant], owner) -> None:
    """Even a privileged writer cannot link a child in tenant A to a parent in tenant B."""
    a, b = two_tenants
    with scoped_session(org_id=b.org_id, user_id=b.owner_id) as ts:
        b_client = _insert_client(ts, b.org_id, "B-client")
    with pytest.raises(Exception, match=r"foreign key|violates"):
        owner.execute(
            "INSERT INTO sf_connections (organization_id, client_id, label, declared_org_type, org_type, sf_org_id,"
            " instance_url) VALUES (%s, %s, 'x', 'sandbox', 'sandbox', '00D000000000001AAA', 'https://x.my.salesforce.com')",
            (a.org_id, b_client),
        )


def test_audit_events_are_append_only(two_tenants: tuple[Tenant, Tenant]) -> None:
    a, _ = two_tenants
    with scoped_session(org_id=a.org_id, user_id=a.owner_id) as ts:
        assert ts.session.execute(text("SELECT count(*) FROM audit_events")).scalar_one() >= 1  # org.created
        with pytest.raises((ProgrammingError, DBAPIError)):
            ts.session.execute(text("UPDATE audit_events SET event_type = 'tampered'"))
    with (
        pytest.raises((ProgrammingError, DBAPIError)),
        scoped_session(org_id=a.org_id, user_id=a.owner_id) as ts,
    ):
        ts.session.execute(text("DELETE FROM audit_events"))


def test_worker_role_claims_across_tenants_but_not_other_tables(two_tenants: tuple[Tenant, Tenant]) -> None:
    a, b = two_tenants
    for t in (a, b):
        with scoped_session(org_id=t.org_id, user_id=t.owner_id) as ts:
            ts.session.execute(
                text("INSERT INTO jobs (organization_id, job_type) VALUES (:o, 'salesforce.discovery')"),
                {"o": t.org_id},
            )
            _insert_client(ts, t.org_id, f"client-{t.org_id}")
    with scoped_session(org_id=None, user_id=None, role="worker") as ts:
        assert (
            ts.session.execute(text("SELECT count(*) FROM jobs")).scalar_one() == 2
        )  # may claim across tenants
        assert ts.session.execute(text("SELECT count(*) FROM clients")).scalar_one() == 0  # nothing else

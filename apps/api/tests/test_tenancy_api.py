from __future__ import annotations

import pytest

from .api_helpers import Actor, Api

pytestmark = pytest.mark.db


def test_unauthenticated_requests_are_rejected(api: Api) -> None:
    assert api.get("/auth/me", None).status_code == 401
    r = api.get("/auth/me", None, headers={"Authorization": "Bearer junk"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "TOKEN_INVALID"
    assert r.json()["error"]["request_id"]


def test_create_org_and_me(api: Api) -> None:
    alice = Actor("alice@example.com")
    org = api.create_org(alice)
    me = api.get("/auth/me", alice).json()
    assert me["email"] == "alice@example.com"
    assert [(m["organization_id"], m["role"]) for m in me["memberships"]] == [(org, "OWNER")]


def test_org_header_required_and_membership_enforced(api: Api) -> None:
    alice, mallory = Actor("alice@example.com"), Actor("mallory@example.com")
    org = api.create_org(alice)
    api.create_org(mallory, "Mallory Co")
    assert api.get(f"/organizations/{org}/members", alice).status_code == 422  # header missing
    r = api.get(f"/organizations/{org}/members", mallory, org)  # not a member of org
    assert r.status_code == 404 and r.json()["error"]["code"] == "ORG_NOT_FOUND"
    unknown = "00000000-0000-0000-0000-000000000001"
    r2 = api.get(f"/organizations/{unknown}/members", mallory, unknown)
    assert r2.status_code == 404 and r2.json()["error"]["code"] == "ORG_NOT_FOUND"  # indistinguishable
    assert api.get(f"/organizations/{org}/members", alice, org).status_code == 200


def test_path_org_must_match_header(api: Api) -> None:
    alice = Actor("alice@example.com")
    org1, org2 = api.create_org(alice, "One Co"), api.create_org(alice, "Two Co")
    r = api.get(f"/organizations/{org1}", alice, org2)
    assert r.status_code == 422 and r.json()["error"]["code"] == "ORG_HEADER_MISMATCH"


def test_invitation_flow_and_roles(api: Api) -> None:
    owner, bob = Actor("owner@example.com"), Actor("bob@example.com")
    org = api.create_org(owner)
    api.add_member(owner, org, bob, "ARCHITECT")
    members = {m["email"]: m["role"] for m in api.get(f"/organizations/{org}/members", owner, org).json()}
    assert members == {"owner@example.com": "OWNER", "bob@example.com": "ARCHITECT"}
    # duplicate pending invite -> conflict
    carol = Actor("carol@example.com")
    assert (
        api.post(
            f"/organizations/{org}/members", owner, org, json={"email": carol.email, "role": "QA"}
        ).status_code
        == 201
    )
    dup = api.post(f"/organizations/{org}/members", owner, org, json={"email": carol.email, "role": "QA"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "INVITATION_EXISTS"


def test_role_restrictions(api: Api) -> None:
    owner, admin, dev = Actor("owner@example.com"), Actor("admin@example.com"), Actor("dev@example.com")
    org = api.create_org(owner)
    api.add_member(owner, org, admin, "ADMIN")
    api.add_member(owner, org, dev, "DEVELOPER")
    # DEVELOPER cannot manage members
    assert (
        api.post(
            f"/organizations/{org}/members", dev, org, json={"email": "z@example.com", "role": "VIEWER"}
        ).status_code
        == 403
    )
    # ADMIN cannot mint OWNERs, nor touch the OWNER, nor change policy
    r = api.post(
        f"/organizations/{org}/members", admin, org, json={"email": "z@example.com", "role": "OWNER"}
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "OWNER_ROLE_RESTRICTED"
    owner_id = api.get("/auth/me", owner).json()["id"]
    assert (
        api.patch(f"/organizations/{org}/members/{owner_id}", admin, org, json={"role": "VIEWER"}).status_code
        == 403
    )
    p = api.patch(f"/organizations/{org}/policy", admin, org, json={"production_deployments_enabled": True})
    assert p.status_code == 403 and p.json()["error"]["details"]["required"] == "policy.manage"
    # OWNER can, and it is audited
    ok = api.patch(f"/organizations/{org}/policy", owner, org, json={"production_deployments_enabled": True})
    assert ok.status_code == 200 and ok.json()["policy"]["production_deployments_enabled"] is True
    events = api.get("/audit-events?event_type=organization.policy", owner, org).json()["items"]
    assert events and events[0]["payload"]["after"] == {"production_deployments_enabled": True}
    # DEVELOPER cannot read audit
    assert api.get("/audit-events", dev, org).status_code == 403


def test_last_owner_is_protected(api: Api) -> None:
    owner = Actor("owner@example.com")
    org = api.create_org(owner)
    owner_id = api.get("/auth/me", owner).json()["id"]
    r = api.patch(f"/organizations/{org}/members/{owner_id}", owner, org, json={"role": "ADMIN"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "LAST_OWNER"
    assert api.delete(f"/organizations/{org}/members/{owner_id}", owner, org).status_code == 409


def test_suspended_member_loses_access(api: Api) -> None:
    owner, bob = Actor("owner@example.com"), Actor("bob@example.com")
    org = api.create_org(owner)
    api.add_member(owner, org, bob, "QA")
    bob_id = api.get("/auth/me", bob).json()["id"]
    assert api.get(f"/organizations/{org}/members", bob, org).status_code == 200
    assert (
        api.patch(
            f"/organizations/{org}/members/{bob_id}", owner, org, json={"status": "suspended"}
        ).status_code
        == 200
    )
    assert api.get(f"/organizations/{org}/members", bob, org).status_code == 404


def test_validation_errors_use_standard_shape(api: Api) -> None:
    r = api.post("/organizations", Actor("a@example.com"), json={"name": "x"})
    assert r.status_code == 422
    body = r.json()["error"]
    assert body["code"] == "VALIDATION_FAILED" and body["details"]["errors"]

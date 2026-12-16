from __future__ import annotations

import pytest
from sqlalchemy import select

from agentforge.core.db import scoped_session
from agentforge.db.models import SfConnection
from agentforge.modules.salesforce import vault

from .api_helpers import Actor, Api, Team
from .fakes.salesforce import FakeSalesforce

pytestmark = pytest.mark.db


def _connect_start(api: Api, team: Team, client: str, env: str = "sandbox", actor: str = "ARCHITECT"):
    return api.post(
        f"/clients/{client}/salesforce/connect",
        team[actor],
        team.org,
        json={"environment": env, "label": "Org"},
    )


def test_full_connect_flow_stores_encrypted_tokens_and_verified_identity(
    api: Api, sf: FakeSalesforce, owner
) -> None:
    team = Team(api)
    client = team.client()
    conn = team.connect(sf, client, "sandbox", "Globex UAT")
    assert conn["org_type"] == "sandbox" and conn["sf_org_id"] == sf.org_id
    assert (
        conn["api_version"] == "68.0"
        and conn["scopes"] == ["api", "refresh_token"]
        and conn["status"] == "connected"
    )
    blob = str(conn).lower()
    assert (
        "token" not in blob.replace("refresh_token", "")
        and sf.refresh_token not in blob
        and sf.access_token not in blob
    )
    # at rest: ciphertext only
    row = owner.execute("SELECT token_envelope FROM sf_connections WHERE id = %s", (conn["id"],)).fetchone()
    assert sf.access_token.encode() not in bytes(row[0]) and sf.refresh_token.encode() not in bytes(row[0])
    # tokens only ever went to Salesforce hosts and only the instance host got bearer calls
    assert sf.bearer_hosts() == {"acme.my.salesforce.com"}
    events = api.get("/audit-events?event_type=connection.", team.owner, team.org).json()["items"]
    assert {e["event_type"] for e in events} >= {"connection.oauth_started", "connection.created"}
    assert sf.access_token not in str(events) and sf.refresh_token not in str(events)


def test_sandbox_uses_test_login_host_and_pkce(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    client = team.client()
    url = _connect_start(api, team, client, "sandbox").json()["authorize_url"]
    assert url.startswith("https://test.salesforce.com/services/oauth2/authorize?")
    assert "code_challenge_method=S256" in url and "scope=api+refresh_token" in url
    prod = _connect_start(api, team, client, "production").json()["authorize_url"]
    assert prod.startswith("https://login.salesforce.com/")


def test_state_is_single_use_and_user_bound(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    client = team.client()
    state = sf.capture_challenge(_connect_start(api, team, client).json()["authorize_url"])
    # another user cannot redeem it
    thief = api.post(
        "/salesforce/oauth/callback", team["ADMIN"], team.org, json={"code": sf.code, "state": state}
    )
    assert thief.status_code == 422 and thief.json()["error"]["code"] == "OAUTH_STATE_INVALID"
    ok = api.post(
        "/salesforce/oauth/callback", team["ARCHITECT"], team.org, json={"code": sf.code, "state": state}
    )
    assert ok.status_code == 201
    replay = api.post(
        "/salesforce/oauth/callback", team["ARCHITECT"], team.org, json={"code": sf.code, "state": state}
    )
    assert replay.status_code == 422 and replay.json()["error"]["code"] == "OAUTH_STATE_INVALID"
    bogus = api.post(
        "/salesforce/oauth/callback", team["ARCHITECT"], team.org, json={"code": "x" * 10, "state": "s" * 30}
    )
    assert bogus.json()["error"]["code"] == "OAUTH_STATE_INVALID"


def test_state_is_consumed_even_when_the_exchange_fails(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    state = sf.capture_challenge(_connect_start(api, team, team.client()).json()["authorize_url"])
    bad = api.post(
        "/salesforce/oauth/callback", team["ARCHITECT"], team.org, json={"code": "wrong-code", "state": state}
    )
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "OAUTH_EXCHANGE_FAILED"
    again = api.post(
        "/salesforce/oauth/callback", team["ARCHITECT"], team.org, json={"code": sf.code, "state": state}
    )
    assert again.json()["error"]["code"] == "OAUTH_STATE_INVALID"


def test_declared_environment_must_match_the_org(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    client = team.client()
    sf.is_sandbox, sf.org_type = False, "Enterprise Edition"  # really production
    state = sf.capture_challenge(_connect_start(api, team, client, "sandbox").json()["authorize_url"])
    r = api.post(
        "/salesforce/oauth/callback", team["ARCHITECT"], team.org, json={"code": sf.code, "state": state}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "ORG_TYPE_MISMATCH"
    assert r.json()["error"]["details"] == {"declared": "sandbox", "actual": "production"}
    assert api.get("/salesforce/connections", team.owner, team.org).json() == []  # nothing stored
    assert sf.revoked, "tokens of a rejected connection are revoked"
    assert any(
        e["event_type"] == "connection.rejected_type_mismatch"
        for e in api.get("/audit-events", team.owner, team.org).json()["items"]
    )


@pytest.mark.parametrize(
    "is_sandbox,org_type,declared,expected",
    [
        (True, "Enterprise Edition", "sandbox", "sandbox"),
        (False, "Developer Edition", "developer_edition", "developer_edition"),
        (False, "Enterprise Edition", "production", "production"),
    ],
)
def test_all_three_environments_connect(
    api: Api, sf: FakeSalesforce, is_sandbox: bool, org_type: str, declared: str, expected: str
) -> None:
    team = Team(api)
    sf.is_sandbox, sf.org_type = is_sandbox, org_type
    conn = team.connect(sf, team.client(), declared)
    assert conn["org_type"] == expected
    assert conn["deploy_enabled"] is (expected != "production")  # production is opt-in (ADR-0002)


def test_developer_edition_cannot_masquerade_as_production(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    sf.is_sandbox, sf.org_type = False, "Developer Edition"
    state = sf.capture_challenge(
        _connect_start(api, team, team.client(), "production").json()["authorize_url"]
    )
    r = api.post(
        "/salesforce/oauth/callback", team["ARCHITECT"], team.org, json={"code": sf.code, "state": state}
    )
    assert r.json()["error"]["code"] == "ORG_TYPE_MISMATCH"


def test_excess_scopes_are_refused(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    sf.scopes = "api refresh_token full"
    state = sf.capture_challenge(_connect_start(api, team, team.client()).json()["authorize_url"])
    r = api.post(
        "/salesforce/oauth/callback", team["ARCHITECT"], team.org, json={"code": sf.code, "state": state}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "SCOPES_EXCESSIVE"
    assert sf.revoked


def test_non_salesforce_instance_url_never_receives_tokens(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    sf.instance_url = "https://evil.example.com"
    state = sf.capture_challenge(_connect_start(api, team, team.client()).json()["authorize_url"])
    r = api.post(
        "/salesforce/oauth/callback", team["ARCHITECT"], team.org, json={"code": sf.code, "state": state}
    )
    assert r.status_code == 502 and r.json()["error"]["code"] == "OAUTH_RESPONSE_UNSAFE"
    assert "evil.example.com" not in sf.hosts_called()


def test_org_id_mismatch_between_identity_and_org_record_is_refused(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    state = sf.capture_challenge(_connect_start(api, team, team.client()).json()["authorize_url"])
    original = sf._query

    def lying(soql: str):  # Organization record claims a different org than the identity
        resp = original(soql)
        if "FROM Organization" in soql:
            import httpx

            return httpx.Response(
                200,
                json={
                    "records": [
                        {"Id": "00D5g000000OTHEAAA", "Name": "x", "IsSandbox": True, "OrganizationType": "x"}
                    ]
                },
            )
        return resp

    sf._query = lying  # type: ignore[method-assign]
    r = api.post(
        "/salesforce/oauth/callback", team["ARCHITECT"], team.org, json={"code": sf.code, "state": state}
    )
    assert r.status_code == 502 and r.json()["error"]["code"] == "ORG_VERIFICATION_FAILED"


def test_reauthorizing_the_same_org_updates_credentials_not_identity(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    client = team.client()
    first = team.connect(sf, client)
    sf.refresh_token = "rt-new-0123456789"
    second = team.connect(sf, client)
    assert second["id"] == first["id"]
    assert len(api.get("/salesforce/connections", team.owner, team.org).json()) == 1


def test_connect_permissions(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    client = team.client()
    for role in ("DEVELOPER", "QA", "VIEWER"):
        assert _connect_start(api, team, client, actor=role).status_code == 403
    for role in ("OWNER", "ADMIN", "ARCHITECT"):
        assert _connect_start(api, team, client, actor=role).status_code == 200
    conn = team.connect(sf, client)
    assert api.get(f"/salesforce/connections/{conn['id']}", team["VIEWER"], team.org).status_code == 200
    assert api.post(f"/salesforce/connections/{conn['id']}/test", team["VIEWER"], team.org).status_code == 403
    assert api.delete(f"/salesforce/connections/{conn['id']}", team["DEVELOPER"], team.org).status_code == 403


def test_connection_test_ok_and_identity_drift(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    conn = team.connect(sf, team.client())
    ok = api.post(f"/salesforce/connections/{conn['id']}/test", team["ARCHITECT"], team.org).json()
    assert ok["ok"] is True and ok["org_type"] == "sandbox"
    sf.org_id = "00D5g000000DRIFAAA"  # credentials now resolve to a different org
    bad = api.post(f"/salesforce/connections/{conn['id']}/test", team["ARCHITECT"], team.org).json()
    assert bad["ok"] is False and bad["status"] == "error"
    assert api.get(f"/salesforce/connections/{conn['id']}", team.owner, team.org).json()["status"] == "error"


def test_expired_session_is_refreshed_transparently_and_persisted(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    conn = team.connect(sf, team.client())
    sf.expire_access_token()
    assert (
        api.post(f"/salesforce/connections/{conn['id']}/test", team["ARCHITECT"], team.org).json()["ok"]
        is True
    )
    assert sf.refreshes == 1
    with scoped_session(org_id=__import__("uuid").UUID(team.org), user_id=None) as ts:
        row = ts.session.execute(select(SfConnection)).scalar_one()
        assert vault.open_(row.id, row.token_envelope).access_token == "at-refreshed-1"


def test_revoked_refresh_token_marks_connection_expired(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    conn = team.connect(sf, team.client())
    sf.expire_access_token()
    sf.refresh_token = "rotated-away"
    r = api.post(f"/salesforce/connections/{conn['id']}/test", team["ARCHITECT"], team.org).json()
    assert r["ok"] is False and r["status"] == "expired"


def test_disconnect_revokes_and_wipes_credentials(api: Api, sf: FakeSalesforce, owner) -> None:
    team = Team(api)
    conn = team.connect(sf, team.client())
    assert api.delete(f"/salesforce/connections/{conn['id']}", team["ADMIN"], team.org).status_code == 204
    assert sf.refresh_token in sf.revoked
    row = owner.execute(
        "SELECT token_envelope, status, deploy_enabled FROM sf_connections WHERE id=%s", (conn["id"],)
    ).fetchone()
    assert row == (None, "disconnected", False)
    assert api.get("/salesforce/connections", team.owner, team.org).json() == []
    again = api.post(f"/salesforce/connections/{conn['id']}/discover", team["ARCHITECT"], team.org)
    assert again.status_code == 409


def test_production_deploy_flag_requires_owner_and_policy(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    sf.is_sandbox, sf.org_type = False, "Enterprise Edition"
    conn = team.connect(sf, team.client(), "production")
    assert conn["deploy_enabled"] is False
    path = f"/salesforce/connections/{conn['id']}"
    # policy still off -> even the OWNER is refused
    r = api.patch(path, team.owner, team.org, json={"deploy_enabled": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "PRODUCTION_DISABLED_BY_POLICY"
    assert (
        api.patch(
            f"/organizations/{team.org}/policy",
            team.owner,
            team.org,
            json={"production_deployments_enabled": True},
        ).status_code
        == 200
    )
    # ADMIN may not flip a production connection; OWNER may
    assert api.patch(path, team["ADMIN"], team.org, json={"deploy_enabled": True}).status_code == 403
    assert (
        api.patch(path, team.owner, team.org, json={"deploy_enabled": True}).json()["deploy_enabled"] is True
    )
    flags = list(api.get("/audit-events?event_type=connection.deploy", team.owner, team.org).json()["items"])
    assert flags and flags[0]["payload"]["org_type"] == "production"


def test_connections_are_invisible_across_tenants(api: Api, sf: FakeSalesforce) -> None:
    a, b = Team(api), Team(api)
    conn = a.connect(sf, a.client())
    assert api.get(f"/salesforce/connections/{conn['id']}", b.owner, b.org).status_code == 404
    assert (
        api.get(f"/salesforce/connections/{conn['id']}", b.owner, a.org).status_code == 404
    )  # not a member of a
    assert api.get("/salesforce/connections", b.owner, b.org).json() == []
    assert api.post(f"/salesforce/connections/{conn['id']}/test", b.owner, b.org).status_code == 404


_ = Actor

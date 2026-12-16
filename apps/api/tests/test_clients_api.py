from __future__ import annotations

import pytest

from .api_helpers import Api, Team

pytestmark = pytest.mark.db


def test_client_crud_permissions_and_uniqueness(api: Api) -> None:
    team = Team(api)
    for role in ("QA", "VIEWER"):
        assert api.post("/clients", team[role], team.org, json={"name": "Initech"}).status_code == 403
    created = api.post("/clients", team["DEVELOPER"], team.org, json={"name": "Initech", "notes": "n"})
    assert created.status_code == 201
    cid = created.json()["id"]
    assert (
        api.post("/clients", team["ARCHITECT"], team.org, json={"name": "Initech"}).json()["error"]["code"]
        == "CLIENT_EXISTS"
    )
    assert api.post("/clients", team["ARCHITECT"], team.org, json={"name": "x"}).status_code == 422
    assert api.get(f"/clients/{cid}", team["VIEWER"], team.org).json()["name"] == "Initech"
    assert [c["name"] for c in api.get("/clients", team["VIEWER"], team.org).json()["items"]] == ["Initech"]
    upd = api.patch(f"/clients/{cid}", team["ARCHITECT"], team.org, json={"name": "Initech Ltd"})
    assert upd.json()["name"] == "Initech Ltd"
    assert api.patch(f"/clients/{cid}", team["VIEWER"], team.org, json={"name": "Hax"}).status_code == 403
    other = api.post("/clients", team["ARCHITECT"], team.org, json={"name": "Umbrella"}).json()["id"]
    assert (
        api.patch(f"/clients/{other}", team["ARCHITECT"], team.org, json={"name": "Initech Ltd"}).status_code
        == 409
    )


def test_clients_are_tenant_isolated(api: Api) -> None:
    a, b = Team(api), Team(api)
    cid = a.client("Secret Corp")
    assert api.get(f"/clients/{cid}", b.owner, b.org).status_code == 404
    assert api.patch(f"/clients/{cid}", b["ARCHITECT"], b.org, json={"name": "Taken"}).status_code == 404
    assert api.get("/clients", b.owner, b.org).json()["items"] == []
    # cannot start an OAuth flow against another tenant's client
    r = api.post(
        f"/clients/{cid}/salesforce/connect",
        b["ARCHITECT"],
        b.org,
        json={"environment": "sandbox", "label": "Probe"},
    )
    assert r.status_code == 404

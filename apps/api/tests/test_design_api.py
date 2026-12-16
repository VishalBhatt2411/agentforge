from __future__ import annotations

import pytest

from agentforge.worker import runner

from .api_helpers import Api, Team
from .fakes.salesforce import FakeSalesforce

pytestmark = pytest.mark.db


def test_spec_generation_uses_inventory_and_stays_a_draft(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    p = team.project(sf)
    spec = team.spec(sf, p)
    assert spec["version"] == 1 and spec["status"] == "draft" and spec["snapshot_id"]
    s = spec["spec"]
    assert s["agent"]["developer_name"] == "Sales_Copilot" and s["agent"]["target_api_version"] == "68.0"
    assert all(a["requires_confirmation"] for a in s["actions"] if a["mutates_data"])
    assert api.get(f"/projects/{p['id']}", team["VIEWER"], team.org).json()["status"] == "in_design"
    codes = {f["code"] for f in spec["findings"]}
    assert "ASSUMPTIONS" in codes or "CUSTOM_LOGIC_NOT_GENERATED" in codes
    # Opportunity is not described by the fake org -> discovered (default objects include it) so nothing is claimed unverified
    assert not [f for f in spec["findings"] if f["severity"] == "error"]
    audit = {
        e["event_type"]
        for e in api.get("/audit-events?event_type=spec.", team.owner, team.org).json()["items"]
    }
    assert {"spec.generation_requested", "spec.generated"} <= audit


def test_generation_preconditions(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    p = team.project(sf)
    raw = api.post(
        f"/projects/{p['id']}/requirements", team["DEVELOPER"], team.org, json={"content": "x" * 40}
    ).json()
    url = f"/projects/{p['id']}/specs/generate"
    assert api.post(url, team["VIEWER"], team.org, json={"requirement_id": raw["id"]}).status_code == 403
    r = api.post(url, team["ARCHITECT"], team.org, json={"requirement_id": raw["id"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "REQUIREMENT_NOT_ANALYZED"
    vague = team.analyzed_requirement(sf, p, "Make it smart for everyone, quickly, please do something good.")
    r = api.post(url, team["ARCHITECT"], team.org, json={"requirement_id": vague["id"]})
    assert (
        r.status_code == 409
        and r.json()["error"]["code"] == "BLOCKING_AMBIGUITY"
        and r.json()["error"]["details"]["questions"]
    )
    other = team.project(sf, "Other")
    ok_req = team.analyzed_requirement(sf, other)
    assert (
        api.post(url, team["ARCHITECT"], team.org, json={"requirement_id": ok_req["id"]}).status_code == 404
    )  # wrong project


def test_edit_review_approve_lifecycle_and_immutability(api: Api, sf: FakeSalesforce, owner) -> None:
    team = Team(api)
    p = team.project(sf)
    spec = team.spec(sf, p)
    sid, body = spec["id"], spec["spec"]
    # edit
    body["agent"]["label"] = "Sales Copilot Pro"
    assert (
        api.put(
            f"/specs/{sid}", team["DEVELOPER"], team.org, json={"expected_row_version": 1, "spec": body}
        ).status_code
        == 403
    )
    edited = api.put(
        f"/specs/{sid}", team["ARCHITECT"], team.org, json={"expected_row_version": 1, "spec": body}
    )
    assert (
        edited.status_code == 200
        and edited.json()["row_version"] == 2
        and edited.json()["spec"]["agent"]["label"] == "Sales Copilot Pro"
    )
    stale = api.put(
        f"/specs/{sid}", team["ARCHITECT"], team.org, json={"expected_row_version": 1, "spec": body}
    )
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE_VERSION"
    bad = api.put(
        f"/specs/{sid}",
        team["ARCHITECT"],
        team.org,
        json={"expected_row_version": 2, "spec": {**body, "components": []}},
    )
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "SPEC_INVALID"
    # api version is a fact about the org: edits cannot change it
    body["agent"]["target_api_version"] = "60.0"
    fixed = api.put(
        f"/specs/{sid}", team["ARCHITECT"], team.org, json={"expected_row_version": 2, "spec": body}
    ).json()
    assert fixed["spec"]["agent"]["target_api_version"] == "68.0"
    # review round trip: an edit withdraws review
    assert api.post(f"/specs/{sid}/submit", team["ARCHITECT"], team.org).json()["status"] == "in_review"
    assert (
        api.post(
            f"/specs/{sid}/request-changes", team["DEVELOPER"], team.org, json={"comment": "needs work"}
        ).status_code
        == 403
    )
    assert (
        api.post(
            f"/specs/{sid}/request-changes", team["ARCHITECT"], team.org, json={"comment": "needs work"}
        ).json()["status"]
        == "draft"
    )
    # approve: only architects
    for role in ("OWNER", "ADMIN", "DEVELOPER", "QA", "VIEWER"):
        assert api.post(f"/specs/{sid}/approve", team[role], team.org).status_code == 403
    appr = api.post(f"/specs/{sid}/approve", team["ARCHITECT"], team.org)
    assert appr.status_code == 200 and appr.json()["status"] == "approved" and appr.json()["approved_by"]
    assert api.get(f"/projects/{p['id']}", team["VIEWER"], team.org).json()["status"] == "design_approved"
    # approved specs are read-only at the API and at the database
    assert (
        api.put(
            f"/specs/{sid}", team["ARCHITECT"], team.org, json={"expected_row_version": 3, "spec": body}
        ).json()["error"]["code"]
        == "SPEC_NOT_EDITABLE"
    )
    with pytest.raises(Exception, match="immutable"):
        owner.execute("UPDATE agent_specs SET spec_json = '{}'::jsonb WHERE id = %s", (sid,))
    # revision -> approve supersedes the previous approved spec
    rev = api.post(f"/specs/{sid}/revisions", team["ARCHITECT"], team.org)
    assert rev.status_code == 201 and rev.json()["version"] == 2 and rev.json()["status"] == "draft"
    assert api.post(f"/specs/{rev.json()['id']}/approve", team["ARCHITECT"], team.org).status_code == 200
    listing = {
        s["version"]: s["status"]
        for s in api.get(f"/projects/{p['id']}/specs", team["VIEWER"], team.org).json()
    }
    assert listing == {1: "superseded", 2: "approved"}


def test_blocking_findings_prevent_approval(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    p = team.project(sf)
    spec = team.spec(sf, p)
    body = spec["spec"]
    body["components"][0]["data_requirements"].append(
        {"object": "Ghost__c", "fields": [], "access": "read", "provenance": "verified"}
    )
    body["unresolved_questions"] = [{"question": "Which region?", "blocking": True}]
    saved = api.put(
        f"/specs/{spec['id']}", team["ARCHITECT"], team.org, json={"expected_row_version": 1, "spec": body}
    ).json()
    assert saved["approvable"] is False
    r = api.post(f"/specs/{spec['id']}/approve", team["ARCHITECT"], team.org)
    assert r.status_code == 409 and r.json()["error"]["code"] == "SPEC_HAS_BLOCKERS"
    got = {f["code"] for f in r.json()["error"]["details"]["findings"]}
    assert got == {"OBJECT_NOT_FOUND", "BLOCKING_QUESTION"}
    assert api.get(f"/specs/{spec['id']}", team["VIEWER"], team.org).json()["status"] == "draft"


def test_specs_are_tenant_isolated(api: Api, sf: FakeSalesforce) -> None:
    a, b = Team(api), Team(api)
    spec = a.spec(sf, a.project(sf))
    for method, path in (
        ("get", f"/specs/{spec['id']}"),
        ("post", f"/specs/{spec['id']}/approve"),
        ("post", f"/specs/{spec['id']}/revisions"),
    ):
        assert getattr(api, method)(path, b["ARCHITECT"], b.org).status_code == 404
    assert (
        api.put(
            f"/specs/{spec['id']}",
            b["ARCHITECT"],
            b.org,
            json={"expected_row_version": 1, "spec": spec["spec"]},
        ).status_code
        == 404
    )
    assert runner.run_once("t") is False

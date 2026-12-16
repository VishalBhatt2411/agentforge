from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

import pytest

from agentforge.worker import runner

from .api_helpers import Api, Team
from .fakes.salesforce import FakeSalesforce

pytestmark = pytest.mark.db

AGENT_FILE = "force-app/main/default/aiAuthoringBundles/Sales_Copilot/Sales_Copilot.agent"


def _gen(api: Api, team: Team, project: dict, spec_id: str, role: str = "DEVELOPER"):
    return api.post(f"/projects/{project['id']}/generate", team[role], team.org, json={"spec_id": spec_id})


def test_template_registry_is_visible_and_unverified(api: Api) -> None:
    team = Team(api)
    t = api.get("/templates", team["VIEWER"], team.org).json()
    assert [(x["template_key"], x["verification"], x["api_min"]) for x in t] == [
        ("agentforce.internal.sales_productivity", "unverified", "68.0")
    ]


def test_generation_requires_an_approved_spec_and_permission(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    p = team.project(sf)
    r = api.post(f"/projects/{p['id']}/generate", team["DEVELOPER"], team.org)
    assert r.status_code == 409 and r.json()["error"]["code"] == "SPEC_NOT_APPROVED"
    draft = team.spec(sf, p)
    r = _gen(api, team, p, draft["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "SPEC_NOT_APPROVED"
    approved = api.post(f"/specs/{draft['id']}/approve", team["ARCHITECT"], team.org).json()
    for role in ("VIEWER",):
        assert _gen(api, team, p, approved["id"], role).status_code == 403
    assert _gen(api, team, p, "00000000-0000-0000-0000-000000000000").status_code == 404


def test_generation_produces_an_immutable_content_addressed_package(
    api: Api, sf: FakeSalesforce, owner
) -> None:
    team = Team(api)
    p = team.project(sf)
    pkg = team.package(sf, p)
    assert len(pkg["checksum"]) == 64 and pkg["api_version"] == "68.0" and pkg["file_count"] == 4
    assert pkg["unverified_templates"] is True and pkg["status"] == "generated"
    assert pkg["template_set"] == {"agentforce.internal.sales_productivity": "0.1.0"}
    assert api.get(f"/projects/{p['id']}", team["VIEWER"], team.org).json()["status"] == "generated"
    f = api.get(f"/packages/{pkg['id']}/files/{AGENT_FILE}", team["VIEWER"], team.org).json()
    assert 'developer_name: "Sales_Copilot"' in f["content"] and "UNVERIFIED" in f["content"]
    assert f["sha256"] == next(x["sha256"] for x in pkg["manifest"]["files"] if x["path"] == AGENT_FILE)
    run = api.get(f"/projects/{p['id']}/generation-runs", team["VIEWER"], team.org).json()[0]
    assert run["status"] == "completed" and run["template_set"] == pkg["template_set"]
    # zip download is byte-deterministic and matches the manifest
    z1 = api.get(f"/packages/{pkg['id']}/download", team["VIEWER"], team.org).content
    z2 = api.get(f"/packages/{pkg['id']}/download", team["VIEWER"], team.org).content
    assert z1 == z2 and set(zipfile.ZipFile(io.BytesIO(z1)).namelist()) == {
        x["path"] for x in pkg["manifest"]["files"]
    }
    assert api.get(f"/packages/{pkg['id']}/files/../../etc/passwd", team["VIEWER"], team.org).status_code in (
        404,
        422,
    )
    assert api.get(f"/packages/{pkg['id']}/files/nope.txt", team["VIEWER"], team.org).status_code == 404
    # immutable at the database
    with pytest.raises(Exception, match="immutable"):
        owner.execute("UPDATE packages SET checksum = repeat('a', 64) WHERE id = %s", (pkg["id"],))
    with pytest.raises(Exception, match="cannot be deleted"):
        owner.execute("DELETE FROM packages WHERE id = %s", (pkg["id"],))
    audit = {
        e["event_type"]
        for e in api.get("/audit-events?event_type=package.", team.owner, team.org).json()["items"]
    }
    assert {"package.generation_requested", "package.generated", "package.downloaded"} <= audit


def test_same_spec_regenerates_the_same_package_and_changed_spec_supersedes(
    api: Api, sf: FakeSalesforce, owner
) -> None:
    team = Team(api)
    p = team.project(sf)
    spec = team.approved_spec(sf, p)
    first = team.package(sf, p, spec)
    assert _gen(api, team, p, spec["id"]).status_code == 202
    runner.run_once("t")
    pkgs = api.get(f"/projects/{p['id']}/packages", team["VIEWER"], team.org).json()
    assert len(pkgs) == 1 and pkgs[0]["id"] == first["id"] and pkgs[0]["status"] == "generated"
    assert owner.execute("SELECT count(*) FROM generation_runs WHERE status='completed'").fetchone()[0] == 2
    # a revised + approved spec yields a different package; the older one is no longer a candidate
    rev = api.post(f"/specs/{spec['id']}/revisions", team["ARCHITECT"], team.org).json()
    rev["spec"]["agent"]["label"] = "Sales Copilot v2"
    api.put(
        f"/specs/{rev['id']}",
        team["ARCHITECT"],
        team.org,
        json={"expected_row_version": rev["row_version"], "spec": rev["spec"]},
    )
    spec2 = api.post(f"/specs/{rev['id']}/approve", team["ARCHITECT"], team.org).json()
    second = team.package(sf, p, spec2)
    assert second["checksum"] != first["checksum"]
    status = {
        x["id"]: x["status"]
        for x in api.get(f"/projects/{p['id']}/packages", team["VIEWER"], team.org).json()
    }
    assert status == {first["id"]: "superseded", second["id"]: "generated"}


def test_idempotency_key_returns_the_same_run(api: Api, sf: FakeSalesforce, owner) -> None:
    team = Team(api)
    p = team.project(sf)
    spec = team.approved_spec(sf, p)
    h = {"Idempotency-Key": "gen-1"}
    a = api.post(
        f"/projects/{p['id']}/generate", team["DEVELOPER"], team.org, json={"spec_id": spec["id"]}, headers=h
    ).json()
    b = api.post(
        f"/projects/{p['id']}/generate", team["DEVELOPER"], team.org, json={"spec_id": spec["id"]}, headers=h
    ).json()
    assert a["id"] == b["id"] and a["job_id"] == b["job_id"]
    assert owner.execute("SELECT count(*) FROM generation_runs").fetchone()[0] == 1


def test_tampered_storage_is_detected_on_read_and_download(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    p = team.project(sf)
    pkg = team.package(sf, p)
    target = Path(os.environ["STORAGE_LOCAL_ROOT"]) / team.org / pkg["id"] / AGENT_FILE
    target.write_bytes(target.read_bytes() + b"\n# injected\n")
    r = api.get(f"/packages/{pkg['id']}/files/{AGENT_FILE}", team["VIEWER"], team.org)
    assert r.status_code == 409 and r.json()["error"]["code"] == "PACKAGE_TAMPERED"
    assert api.get(f"/packages/{pkg['id']}/download", team["VIEWER"], team.org).status_code == 409


def test_spec_revoked_before_the_job_runs_fails_the_run_cleanly(api: Api, sf: FakeSalesforce, owner) -> None:
    team = Team(api)
    p = team.project(sf)
    spec = team.approved_spec(sf, p)
    run = _gen(api, team, p, spec["id"]).json()
    rev = api.post(f"/specs/{spec['id']}/revisions", team["ARCHITECT"], team.org).json()
    api.post(
        f"/specs/{rev['id']}/approve", team["ARCHITECT"], team.org
    )  # supersedes the spec the queued job targets
    runner.run_once("t")
    r = api.get(f"/projects/{p['id']}/generation-runs", team["VIEWER"], team.org).json()
    failed = next(x for x in r if x["id"] == run["id"])
    assert failed["status"] == "failed" and failed["error"]["code"] == "SPEC_NOT_APPROVED"
    assert owner.execute("SELECT count(*) FROM packages").fetchone()[0] == 0


def test_old_api_versions_have_no_adapter(api: Api, sf: FakeSalesforce, owner) -> None:
    team = Team(api)
    sf.api_versions = ("66.0", "67.0")
    p = team.project(sf)
    assert p["target_api_version"] == "67.0"
    spec = team.spec(sf, p, discover=False)
    assert any(f["code"] == "API_VERSION_UNSUPPORTED" and f["severity"] == "error" for f in spec["findings"])
    assert (
        api.post(f"/specs/{spec['id']}/approve", team["ARCHITECT"], team.org).json()["error"]["code"]
        == "SPEC_HAS_BLOCKERS"
    )


def test_packages_are_tenant_isolated(api: Api, sf: FakeSalesforce) -> None:
    a, b = Team(api), Team(api)
    pkg = a.package(sf, a.project(sf))
    for path in (
        f"/packages/{pkg['id']}",
        f"/packages/{pkg['id']}/files/{AGENT_FILE}",
        f"/packages/{pkg['id']}/download",
    ):
        assert api.get(path, b.owner, b.org).status_code == 404
    assert api.get(f"/projects/{pkg['project_id']}/packages", b.owner, b.org).status_code == 404
    assert api.post(f"/projects/{pkg['project_id']}/generate", b["DEVELOPER"], b.org).status_code == 404

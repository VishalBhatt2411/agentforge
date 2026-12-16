from __future__ import annotations

import pytest
import yaml

from agentforge.worker import runner

from .api_helpers import Api, Team
from .fakes.cli import FakeCli
from .fakes.salesforce import FakeSalesforce

pytestmark = pytest.mark.db


def _cases(api: Api, team: Team, spec: dict) -> list[dict]:
    assert api.post(f"/specs/{spec['id']}/tests/generate", team["QA"], team.org).status_code == 202
    assert runner.run_once("t")
    return api.get(f"/specs/{spec['id']}/tests", team["VIEWER"], team.org).json()


def _mark_deployed(owner, team: Team, project: dict, pkg: dict) -> None:
    owner.execute(
        "SET session_replication_role = replica"
    )  # arrange only: the deployment module has its own tests
    owner.execute(
        "INSERT INTO deployments (organization_id, project_id, package_id, package_checksum, connection_id, sf_org_id, org_type, status, requested_by) "
        "SELECT %s, %s, %s, %s, %s, sf_org_id, org_type, 'succeeded', (SELECT id FROM users LIMIT 1) FROM sf_connections WHERE id = %s",
        (
            team.org,
            project["id"],
            pkg["id"],
            pkg["checksum"],
            project["connection"]["id"],
            project["connection"]["id"],
        ),
    )
    owner.execute("SET session_replication_role = origin")


def _validated(api: Api, team: Team, pkg: dict) -> None:
    api.post(f"/packages/{pkg['id']}/validations", team["QA"], team.org, json={"kind": "static"})
    assert runner.run_once("t")


def test_test_generation_requires_an_approved_spec_and_is_idempotent(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    p = team.project(sf)
    draft = team.spec(sf, p)
    assert (
        api.post(f"/specs/{draft['id']}/tests/generate", team["QA"], team.org).json()["error"]["code"]
        == "SPEC_NOT_APPROVED"
    )
    spec = api.post(f"/specs/{draft['id']}/approve", team["ARCHITECT"], team.org).json()
    assert api.post(f"/specs/{spec['id']}/tests/generate", team["VIEWER"], team.org).status_code == 403
    cases = _cases(api, team, spec)
    assert {c["test_type"] for c in cases} >= {
        "positive",
        "negative",
        "security",
        "permission",
        "hallucination",
    } and all(c["version"] == 1 for c in cases)
    again = _cases(api, team, spec)  # same spec -> same cases -> no new version
    assert [c["id"] for c in again] == [c["id"] for c in cases]


def test_test_run_preconditions_in_order(api: Api, sf: FakeSalesforce, cli: FakeCli, owner) -> None:
    team = Team(api)
    p = team.project(sf)
    spec = team.approved_spec(sf, p)
    pkg = team.package(sf, p, spec)
    url = f"/packages/{pkg['id']}/test-runs"

    def code(role: str = "QA") -> str:
        r = api.post(url, team[role], team.org, json={})
        return r.json().get("error", {}).get("code", str(r.status_code))

    assert code("VIEWER") == "PERMISSION_DENIED"
    assert code() == "PACKAGE_NOT_VALIDATED"
    _validated(api, team, pkg)
    assert code() == "NO_TEST_CASES"
    _cases(api, team, spec)
    assert code() == "PACKAGE_NOT_DEPLOYED_TO_TEST_ORG"
    _mark_deployed(owner, team, p, pkg)
    assert api.post(url, team["QA"], team.org, json={}).status_code == 202


def test_agent_tests_run_in_the_cli_and_pass(api: Api, sf: FakeSalesforce, cli: FakeCli, owner) -> None:
    team = Team(api)
    p = team.project(sf)
    spec = team.approved_spec(sf, p)
    pkg = team.package(sf, p, spec)
    _validated(api, team, pkg)
    cases = _cases(api, team, spec)
    _mark_deployed(owner, team, p, pkg)
    r = api.post(f"/packages/{pkg['id']}/test-runs", team["QA"], team.org, json={}).json()
    runner.run_once("t")
    run = api.get(f"/test-runs/{r['id']}", team["VIEWER"], team.org).json()
    assert (
        run["status"] == "passed"
        and run["org_type"] == "sandbox"
        and run["results"]["passed"] == 1
        and run["sf_run_id"] == "4KBFAKE000000001"
    )
    assert run["results"]["spec_format_verified"] is False
    assert cli.commands()[-3:] == ["org login access-token", "agent test create", "agent test run"]
    spec_doc = yaml.safe_load(cli.calls[-2].spec_yaml)
    assert len(spec_doc["testCases"]) == len(cases) and spec_doc["subjectName"] == "Sales_Copilot"
    assert (
        "--force-overwrite" in cli.calls[-2].argv
        and cli.calls[-1].argv[cli.calls[-1].argv.index("--result-format") + 1] == "json"
    )
    assert [
        x["id"] for x in api.get(f"/packages/{pkg['id']}/test-runs", team["VIEWER"], team.org).json()
    ] == [r["id"]]


def test_failing_and_unrecognised_results_are_never_a_pass(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    p = team.project(sf)
    spec = team.approved_spec(sf, p)
    pkg = team.package(sf, p, spec)
    _validated(api, team, pkg)
    _cases(api, team, spec)
    _mark_deployed(owner, team, p, pkg)
    cli.test_results = {
        "testCases": [
            {
                "testNumber": 1,
                "inputs": {"utterance": "x"},
                "testResults": [{"name": "topic", "result": "FAILURE"}],
            }
        ]
    }
    r1 = api.post(f"/packages/{pkg['id']}/test-runs", team["QA"], team.org, json={}).json()
    runner.run_once("t")
    assert api.get(f"/test-runs/{r1['id']}", team["VIEWER"], team.org).json()["status"] == "failed"
    cli.test_results = {"weird": True}
    r2 = api.post(f"/packages/{pkg['id']}/test-runs", team["QA"], team.org, json={}).json()
    runner.run_once("t")
    run2 = api.get(f"/test-runs/{r2['id']}", team["VIEWER"], team.org).json()
    assert run2["status"] == "error" and "Unrecognised" in run2["results"]["message"]
    cli.test_create_ok = False
    r3 = api.post(f"/packages/{pkg['id']}/test-runs", team["QA"], team.org, json={}).json()
    runner.run_once("t")
    assert api.get(f"/test-runs/{r3['id']}", team["VIEWER"], team.org).json()["status"] == "error"


def test_tests_never_run_in_production(api: Api, sf: FakeSalesforce, cli: FakeCli, owner) -> None:
    team = Team(api)
    sf.is_sandbox, sf.org_type = False, "Enterprise Edition"
    client = team.client("Prod")
    conn = team.connect(sf, client, "production")
    p = {
        **api.post(
            "/projects",
            team["ARCHITECT"],
            team.org,
            json={"client_id": client, "connection_id": conn["id"], "name": "Prod Agent"},
        ).json(),
        "connection": conn,
    }
    spec = team.approved_spec(sf, p)
    pkg = team.package(sf, p, spec)
    _validated(api, team, pkg)
    _cases(api, team, spec)
    r = api.post(f"/packages/{pkg['id']}/test-runs", team["QA"], team.org, json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_ALLOWED_IN_PRODUCTION"
    with pytest.raises(Exception, match="ck_testrun_not_production"):  # and the database itself refuses
        owner.execute(
            "INSERT INTO test_runs (organization_id, project_id, package_id, package_checksum, connection_id, org_type) VALUES (%s,%s,%s,%s,%s,'production')",
            (team.org, p["id"], pkg["id"], pkg["checksum"], conn["id"]),
        )
    assert cli.calls == []


def test_test_artifacts_are_tenant_isolated(api: Api, sf: FakeSalesforce) -> None:
    a, b = Team(api), Team(api)
    p = a.project(sf)
    spec = a.approved_spec(sf, p)
    pkg = a.package(sf, p, spec)
    assert api.get(f"/specs/{spec['id']}/tests", b.owner, b.org).status_code == 404
    assert api.post(f"/specs/{spec['id']}/tests/generate", b["QA"], b.org).status_code == 404
    assert api.post(f"/packages/{pkg['id']}/test-runs", b["QA"], b.org, json={}).status_code == 404

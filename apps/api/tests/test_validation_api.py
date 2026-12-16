from __future__ import annotations

import os
from pathlib import Path

import pytest

from agentforge.worker import runner

from .api_helpers import Api, Team
from .fakes.cli import FAKE_JOB_ID, FakeCli
from .fakes.salesforce import FakeSalesforce

pytestmark = pytest.mark.db
AGENT_FILE = "force-app/main/default/aiAuthoringBundles/Sales_Copilot/Sales_Copilot.agent"


def _validate(api: Api, team: Team, pkg: dict, kind: str, role: str = "DEVELOPER", **extra):
    return api.post(f"/packages/{pkg['id']}/validations", team[role], team.org, json={"kind": kind, **extra})


def _run(api: Api, team: Team, pkg: dict, kind: str) -> dict:
    r = _validate(api, team, pkg, kind)
    assert r.status_code == 202, r.text
    assert runner.run_once("t")
    return api.get(f"/validations/{r.json()['id']}", team["VIEWER"], team.org).json()


def _prod(team: Team, sf: FakeSalesforce, api: Api) -> dict:
    sf.is_sandbox, sf.org_type = False, "Enterprise Edition"
    client = team.client("Prod Client")
    conn = team.connect(sf, client, "production")
    p = api.post(
        "/projects",
        team["ARCHITECT"],
        team.org,
        json={"client_id": client, "connection_id": conn["id"], "name": "Prod Copilot"},
    )
    return {**p.json(), "connection": conn}


def test_static_validation_passes_and_marks_the_package_valid(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    pkg = team.package(sf, team.project(sf))
    run = _run(api, team, pkg, "static")
    assert (
        run["status"] == "passed"
        and run["package_checksum"] == pkg["checksum"]
        and run["results"]["passed"] is True
    )
    names = {c["name"]: c["status"] for c in run["results"]["checks"]}
    assert names["manifest_matches_files"] == names["package_checksum"] == names["no_secrets"] == "pass"
    assert (
        names["template_verification"] == "warn"
        and names["agent_identity"] == "pass"
        and names["has_topics"] == "pass"
    )
    assert api.get(f"/packages/{pkg['id']}", team["VIEWER"], team.org).json()["status"] == "valid"


def test_static_validation_reports_tampering_as_a_failed_check(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    pkg = team.package(sf, team.project(sf))
    target = Path(os.environ["STORAGE_LOCAL_ROOT"]) / team.org / pkg["id"] / AGENT_FILE
    target.write_text(target.read_text() + '\n# password: "hunter2hunter2hunter2"\n')
    run = _run(api, team, pkg, "static")
    failed = {c["name"] for c in run["results"]["checks"] if c["status"] == "fail"}
    assert (
        run["status"] == "failed" and {"manifest_matches_files", "package_checksum", "no_secrets"} <= failed
    )
    assert api.get(f"/packages/{pkg['id']}", team["VIEWER"], team.org).json()["status"] == "invalid"


def test_cli_agent_validate_runs_isolated_with_the_token_only_in_env(
    api: Api, sf: FakeSalesforce, cli: FakeCli
) -> None:
    team = Team(api)
    pkg = team.package(sf, team.project(sf))
    run = _run(api, team, pkg, "cli_agent_validate")
    assert run["status"] == "passed" and run["results"]["cli_version"].startswith("@salesforce/cli/2.152.14")
    assert (
        run["sf_org_id"] == sf.org_id and run["results"]["org_type"] == "sandbox" and run["sf_job_id"] is None
    )
    assert cli.commands() == ["--version", "org login access-token", "agent validate authoring-bundle"]
    login, validate = cli.calls[1], cli.calls[2]
    assert AGENT_FILE in validate.cwd_files and "sfdx-project.json" in validate.cwd_files
    real_home = os.path.expanduser("~")
    for c in cli.calls:
        assert (
            c.env["HOME"] != real_home and c.env["USERPROFILE"] == c.env["HOME"] and "afws-" in c.env["HOME"]
        )
        assert not any(sf.access_token in a for a in c.argv)  # token NEVER in argv
        assert "--json" in c.argv or c.argv[1:] == ["--version"]
    assert login.env["SF_ACCESS_TOKEN"] == sf.access_token and "SF_ACCESS_TOKEN" not in validate.env
    assert (
        "--no-prompt" in login.argv
        and "--instance-url" in login.argv
        and login.argv[login.argv.index("--instance-url") + 1] == "https://acme.my.salesforce.com"
    )
    assert (
        validate.argv[validate.argv.index("--api-name") + 1] == "Sales_Copilot"
        and "--api-version" in validate.argv
    )
    assert all(isinstance(a, str) and ";" not in a and "&" not in a for c in cli.calls for a in c.argv)
    assert not validate.cwd.exists(), "workspace must be deleted after the run"


def test_cli_failures_are_recorded_honestly(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    team = Team(api)
    pkg = team.package(sf, team.project(sf))
    cli.agent_validate_ok = False
    run = _run(api, team, pkg, "cli_agent_validate")
    assert (
        run["status"] == "failed"
        and "unexpected token" in run["results"]["message"]
        and run["results"]["passed"] is False
    )
    cli.login_ok = False
    run = _run(api, team, pkg, "cli_agent_validate")
    assert run["status"] == "error" and run["results"]["error"]["code"] == "CLI_LOGIN_FAILED"


def test_secrets_in_cli_output_are_redacted(api: Api, sf: FakeSalesforce, cli: FakeCli, owner) -> None:
    team = Team(api)
    pkg = team.package(sf, team.project(sf))
    cli.agent_validate_ok = False
    cli.leak_token_in_output = "Bearer abcdefghijklmnopqrstuvwxyz0123456789"
    run = _run(api, team, pkg, "cli_agent_validate")
    assert "abcdefghijklmnopqrstuvwxyz0123456789" not in str(
        run
    ) and "abcdefghijklmnopqrstuvwxyz0123456789" not in str(
        owner.execute("SELECT results FROM validation_runs").fetchall()
    )


def test_tampered_package_never_reaches_the_org(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    team = Team(api)
    pkg = team.package(sf, team.project(sf))
    (Path(os.environ["STORAGE_LOCAL_ROOT"]) / team.org / pkg["id"] / "sfdx-project.json").write_text("{}")
    r = _validate(api, team, pkg, "cli_deploy_validate")
    assert r.status_code == 202
    contacts = len(sf.requests)
    runner.run_once("t")
    run = api.get(f"/validations/{r.json()['id']}", team["VIEWER"], team.org).json()
    assert (
        run["status"] == "error" and run["results"]["error"]["code"] == "PACKAGE_TAMPERED" and cli.calls == []
    )
    assert len(sf.requests) == contacts, "a tampered package must not cause any Salesforce contact"


def test_live_org_identity_is_verified_before_any_cli_call(
    api: Api, sf: FakeSalesforce, cli: FakeCli
) -> None:
    team = Team(api)
    pkg = team.package(sf, team.project(sf))
    sf.org_id = "00D5g000000SWAPAAA"  # the credentials now resolve to a different org
    run = _run(api, team, pkg, "cli_agent_validate")
    assert (
        run["status"] == "error"
        and run["results"]["error"]["code"] == "LIVE_ORG_MISMATCH"
        and cli.calls == []
    )


def test_deploy_validation_records_the_job_id_needed_for_quick_deploy(
    api: Api, sf: FakeSalesforce, cli: FakeCli
) -> None:
    team = Team(api)
    pkg = team.package(sf, team.project(sf))
    run = _run(api, team, pkg, "cli_deploy_validate")
    assert (
        run["status"] == "passed"
        and run["sf_job_id"] == FAKE_JOB_ID
        and run["results"]["summary"]["components_deployed"] == 2
    )
    argv = cli.calls[-1].argv
    assert (
        argv[argv.index("--test-level") + 1] == "NoTestRun"
        and argv[argv.index("--source-dir") + 1] == "force-app"
    )
    cli.deploy_validate_ok = False
    bad = _run(api, team, pkg, "cli_deploy_validate")
    assert bad["status"] == "failed" and bad["sf_job_id"] is None
    assert bad["results"]["summary"]["problems"][0]["problem"] == "Invalid topic reference"


def test_production_rules_for_validation(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    team = Team(api)
    p = _prod(team, sf, api)
    pkg = team.package(sf, p)
    r = _validate(api, team, pkg, "cli_agent_validate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_ALLOWED_IN_PRODUCTION"
    assert (
        _validate(api, team, pkg, "cli_deploy_validate").json()["error"]["code"]
        == "PRODUCTION_DISABLED_BY_POLICY"
    )
    api.patch(
        f"/organizations/{team.org}/policy",
        team.owner,
        team.org,
        json={"production_deployments_enabled": True},
    )
    assert (
        _validate(api, team, pkg, "cli_deploy_validate").json()["error"]["code"]
        == "PRODUCTION_CONNECTION_NOT_ENABLED"
    )
    api.patch(
        f"/salesforce/connections/{p['connection']['id']}",
        team.owner,
        team.org,
        json={"deploy_enabled": True},
    )
    run = _run(api, team, pkg, "cli_deploy_validate")
    argv = cli.calls[-1].argv
    assert run["status"] == "passed" and argv[argv.index("--test-level") + 1] == "RunLocalTests"
    assert run["results"]["org_type"] == "production"


def test_validation_permissions_supersession_and_isolation(
    api: Api, sf: FakeSalesforce, cli: FakeCli
) -> None:
    a, b = Team(api), Team(api)
    p = a.project(sf)
    pkg = a.package(sf, p)
    assert _validate(api, a, pkg, "static", "VIEWER").status_code == 403
    assert _validate(api, a, pkg, "static", "QA").status_code == 202  # QA may run validations
    runner.run_once("t")
    for path in (f"/packages/{pkg['id']}/validations", f"/validations/{__import__('uuid').uuid4()}"):
        assert api.get(path, b.owner, b.org).status_code == 404
    assert (
        api.post(
            f"/packages/{pkg['id']}/validations", b["ARCHITECT"], b.org, json={"kind": "static"}
        ).status_code
        == 404
    )

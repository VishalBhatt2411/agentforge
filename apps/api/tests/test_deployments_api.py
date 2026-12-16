"""Approval binding (owner override #3, ADR-0008) and the worker's pre-flight — the heart of the product's safety story."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentforge.worker import runner

from .api_helpers import Api, Team
from .fakes.cli import FAILED_REPORT, FAKE_JOB_ID, QUICK_JOB_ID, START_JOB_ID, FakeCli
from .fakes.salesforce import FakeSalesforce

pytestmark = pytest.mark.db
PROD_ORG = "00D5g000000PRODAAA"
SBX_ORG = "00D5g000000FAKEAAA"
NOBODY = "00000000-0000-0000-0000-000000000000"


# ───────────────────────── helpers ─────────────────────────


def run_jobs(n: int = 1) -> None:
    for _ in range(n):
        assert runner.run_once("t")


def post(api: Api, team: Team, role: str, path: str, **kw: Any):
    return api.post(path, team[role], team.org, **kw)


def code(r) -> str:
    return r.json().get("error", {}).get("code", f"HTTP{r.status_code}")


def violation_codes(r) -> set[str]:
    return {v["code"] for v in r.json()["error"]["details"].get("violations", [])}


def validate(api: Api, team: Team, pkg: dict, kind: str, connection_id: str | None = None) -> dict:
    body: dict[str, Any] = {"kind": kind}
    if connection_id:
        body["connection_id"] = connection_id
    r = post(api, team, "DEVELOPER", f"/packages/{pkg['id']}/validations", json=body)
    assert r.status_code == 202, r.text
    run_jobs()
    run = api.get(f"/validations/{r.json()['id']}", team["VIEWER"], team.org).json()
    assert run["status"] == "passed", run
    return run


def demote(owner, team: Team, role_name: str, new_role: str) -> None:
    owner.execute(
        "UPDATE memberships SET role = %s WHERE organization_id = %s AND user_id = (SELECT id FROM users WHERE email = %s)",
        (new_role, team.org, team[role_name].email),
    )


class Sandbox:
    """A project + valid, CLI-accepted package on a sandbox connection."""

    def __init__(self, api: Api, team: Team, sf: FakeSalesforce) -> None:
        self.api, self.team, self.sf = api, team, sf
        self.project = team.project(sf)
        self.spec = team.approved_spec(sf, self.project)
        self.pkg = team.package(sf, self.project, self.spec)
        self.conn_id = self.project["connection"]["id"]
        validate(api, team, self.pkg, "static")
        validate(
            api, team, self.pkg, "cli_agent_validate"
        )  # lets unverified templates be deployed (ADR-0010)

    def create(self, role: str = "DEVELOPER", **kw: Any):
        return post(
            self.api,
            self.team,
            role,
            f"/projects/{self.project['id']}/deployments",
            json={"package_id": self.pkg["id"]},
            **kw,
        )

    def approved(self) -> dict:
        d = self.create().json()
        assert post(self.api, self.team, "DEVELOPER", f"/deployments/{d['id']}/submit").status_code == 200
        r = post(self.api, self.team, "ADMIN", f"/deployments/{d['id']}/approve", json={})
        assert r.status_code == 200, r.text
        return r.json()

    def execute(self, dep: dict, role: str = "DEVELOPER"):
        return post(self.api, self.team, role, f"/deployments/{dep['id']}/execute")

    def get(self, dep: dict) -> dict:
        return self.api.get(f"/deployments/{dep['id']}", self.team["VIEWER"], self.team.org).json()


def audit_types(owner, org: str) -> list[str]:
    rows = owner.execute(
        "SELECT event_type FROM audit_events WHERE organization_id = %s ORDER BY created_at", (org,)
    ).fetchall()
    return [r[0] for r in rows]


# ───────────────────────── request / submit / approve ─────────────────────────


def test_sandbox_deployment_full_lifecycle_with_binding_and_audit(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    d = s.create().json()
    assert d["status"] == "draft" and d["package_checksum"] == s.pkg["checksum"]
    assert d["sf_org_id"] == SBX_ORG and d["org_type"] == "sandbox" and d["approval"] is None
    assert (
        post(api, team, "DEVELOPER", f"/deployments/{d['id']}/submit").json()["status"] == "pending_approval"
    )
    approved = post(
        api, team, "ADMIN", f"/deployments/{d['id']}/approve", json={"comments": "ship it"}
    ).json()
    ap = approved["approval"]
    assert (
        approved["status"] == "approved" and ap["decision"] == "approved" and ap["approver_role"] == "ADMIN"
    )
    # the approval stores the complete binding tuple: deployment, package + checksum, connection, target org
    assert (
        ap["deployment_id"],
        ap["package_id"],
        ap["package_checksum"],
        ap["connection_id"],
        ap["sf_org_id"],
    ) == (
        d["id"],
        s.pkg["id"],
        s.pkg["checksum"],
        s.conn_id,
        SBX_ORG,
    )
    assert s.execute(approved).status_code == 202
    cli.calls.clear()
    run_jobs()
    final = s.get(d)
    assert final["status"] == "succeeded" and final["completed_at"] and final["failure_code"] is None
    att = final["attempts"][0]
    assert (
        att["status"] == "succeeded" and att["mode"] == "direct" and att["sf_deploy_job_id"] == START_JOB_ID
    )
    assert att["preflight"]["passed"] is True and att["preflight"]["recomputed_checksum"] == s.pkg["checksum"]
    assert att["preflight"]["live_sf_org_id"] == SBX_ORG
    assert "Sales_Copilot" in {c["full_name"] for c in att["components"]}
    assert cli.commands() == [
        "--version",
        "org login access-token",
        "project deploy start",
        "project deploy report",
    ]
    start = cli.calls[2].argv
    assert "--async" in start and start[start.index("--test-level") + 1] == "NoTestRun"
    assert start[start.index("--source-dir") + 1] == "force-app"
    assert all(sf.access_token not in a for c in cli.calls for a in c.argv)
    assert not cli.calls[2].cwd.exists(), "workspace must be removed"
    events = audit_types(owner, team.org)
    for e in (
        "deployment.requested",
        "deployment.submitted",
        "approval.approved",
        "deployment.execution_requested",
        "deployment.started",
        "deployment.succeeded",
    ):
        assert e in events, e


def test_request_preconditions_and_authorization(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    team = Team(api)
    p = team.project(sf)
    pkg = team.package(sf, p)
    url = f"/projects/{p['id']}/deployments"
    for role in ("VIEWER", "QA"):
        assert post(api, team, role, url, json={"package_id": pkg["id"]}).status_code == 403
    assert code(post(api, team, "DEVELOPER", url, json={"package_id": pkg["id"]})) == "PACKAGE_NOT_VALID"
    validate(api, team, pkg, "static")
    r = post(api, team, "DEVELOPER", url, json={"package_id": pkg["id"]})  # ADR-0010: unverified templates
    assert r.status_code == 409 and violation_codes(r) == {"TEMPLATES_UNVERIFIED"}
    validate(api, team, pkg, "cli_agent_validate")
    assert post(api, team, "ARCHITECT", url, json={"package_id": pkg["id"]}).status_code == 201
    assert (
        code(post(api, team, "DEVELOPER", url, json={"package_id": pkg["id"]})) == "DEPLOYMENT_ALREADY_OPEN"
    )
    assert post(api, team, "DEVELOPER", url, json={"package_id": NOBODY}).status_code == 404


def test_request_is_idempotent(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    h = {"Idempotency-Key": "dep-req-1"}
    a, b = s.create(headers=h), s.create(headers=h)
    assert a.status_code == 201 and b.status_code == 201 and a.json()["id"] == b.json()["id"]


def test_only_owner_and_admin_can_decide(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    d = s.create().json()
    post(api, team, "DEVELOPER", f"/deployments/{d['id']}/submit")
    for role in ("ARCHITECT", "DEVELOPER", "QA", "VIEWER"):
        for action, body in (
            ("approve", {}),
            ("reject", {"comments": "no thanks"}),
            ("revoke", {"reason": "nope nope"}),
        ):
            assert post(api, team, role, f"/deployments/{d['id']}/{action}", json=body).status_code == 403, (
                role,
                action,
            )
    assert post(api, team, "OWNER", f"/deployments/{d['id']}/approve", json={}).status_code == 200


def test_cannot_approve_a_draft_or_twice(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    d = s.create().json()
    assert "DEPLOYMENT_NOT_PENDING" in violation_codes(
        post(api, team, "ADMIN", f"/deployments/{d['id']}/approve", json={})
    )
    post(api, team, "DEVELOPER", f"/deployments/{d['id']}/submit")
    assert post(api, team, "ADMIN", f"/deployments/{d['id']}/approve", json={}).status_code == 200
    again = post(api, team, "OWNER", f"/deployments/{d['id']}/approve", json={})
    assert again.status_code == 409 and "DEPLOYMENT_NOT_PENDING" in violation_codes(again)
    assert code(post(api, team, "DEVELOPER", f"/deployments/{d['id']}/submit")) == "DEPLOYMENT_NOT_DRAFT"


def test_self_approval_denied_by_default_policy_controlled_for_non_production(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    d = s.create().json()
    post(api, team, "DEVELOPER", f"/deployments/{d['id']}/submit")
    # the six-role matrix keeps request/approve duties disjoint, so promote the requester to reach the rule
    demote(owner, team, "DEVELOPER", "ADMIN")
    r = post(api, team, "DEVELOPER", f"/deployments/{d['id']}/approve", json={})
    assert r.status_code == 409 and "SELF_APPROVAL_FORBIDDEN" in violation_codes(r)
    patch = api.patch(
        f"/organizations/{team.org}/policy", team.owner, team.org, json={"allow_self_approval": True}
    )
    assert patch.status_code == 200
    assert post(api, team, "DEVELOPER", f"/deployments/{d['id']}/approve", json={}).status_code == 200


def test_reject_requires_a_reason_and_is_final(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    d = s.create().json()
    post(api, team, "DEVELOPER", f"/deployments/{d['id']}/submit")
    assert (
        post(api, team, "ADMIN", f"/deployments/{d['id']}/reject", json={"comments": ""}).status_code == 422
    )
    r = post(api, team, "ADMIN", f"/deployments/{d['id']}/reject", json={"comments": "Wrong topic scope"})
    assert (
        r.status_code == 200
        and r.json()["status"] == "rejected"
        and r.json()["approval"]["decision"] == "rejected"
    )
    assert post(api, team, "ADMIN", f"/deployments/{d['id']}/approve", json={}).status_code == 409
    assert code(s.execute(r.json())) == "DEPLOYMENT_NOT_APPROVED"
    assert s.create().status_code == 201  # a rejected request does not block a new one


# ───────────────────────── revocation ─────────────────────────


def test_revocation_kills_the_approval_before_execution(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    assert s.execute(dep).status_code == 202  # job queued…
    r = post(api, team, "OWNER", f"/deployments/{dep['id']}/revoke", json={"reason": "scope changed"})
    assert (
        r.status_code == 200
        and r.json()["status"] == "failed"
        and r.json()["failure_code"] == "APPROVAL_REVOKED"
    )
    assert (
        r.json()["approval"]["revoked"] is True and r.json()["approval"]["revoke_reason"] == "scope changed"
    )
    cli.calls.clear()
    run_jobs()  # …and the worker refuses it
    assert cli.calls == []
    att = s.get(dep)["attempts"][0]
    assert att["status"] == "blocked"
    assert "DEPLOYMENT_NOT_APPROVED" in {v["code"] for v in att["preflight"]["violations"]}
    again = post(api, team, "OWNER", f"/deployments/{dep['id']}/revoke", json={"reason": "again again"})
    assert code(again) == "DEPLOYMENT_NOT_REVOCABLE"
    assert code(s.execute(dep)) == "DEPLOYMENT_NOT_APPROVED"


# ───────────────────────── worker pre-flight ─────────────────────────


def test_tampered_package_blocks_execution_and_invalidates_the_approval(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    s.execute(dep)
    (Path(os.environ["STORAGE_LOCAL_ROOT"]) / team.org / s.pkg["id"] / "sfdx-project.json").write_text("{}")
    cli.calls.clear()
    contacts = len(sf.requests)
    run_jobs()
    final = s.get(dep)
    assert final["status"] == "failed" and final["failure_code"] == "PACKAGE_TAMPERED"
    assert final["attempts"][0]["preflight"]["approval_invalidated"] is True
    assert cli.calls == [] and len(sf.requests) == contacts, (
        "a bad approval must not cause any Salesforce contact"
    )
    assert "deployment.preflight_blocked" in audit_types(owner, team.org)


def test_live_org_mismatch_invalidates_the_approval(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    s.execute(dep)
    sf.org_id = "00D5g000000SWAPAAA"  # the stored credentials now resolve to a different org
    cli.calls.clear()
    run_jobs()
    final = s.get(dep)
    assert final["status"] == "failed" and final["failure_code"] == "LIVE_ORG_MISMATCH" and cli.calls == []


def test_approver_losing_permission_invalidates_the_approval(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    s.execute(dep)
    demote(owner, team, "ADMIN", "VIEWER")
    cli.calls.clear()
    run_jobs()
    assert s.get(dep)["failure_code"] == "APPROVER_NO_LONGER_AUTHORIZED" and cli.calls == []


def test_recoverable_blocks_keep_the_approval_and_can_be_retried(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    s.execute(dep)
    owner.execute("UPDATE sf_connections SET status = 'error' WHERE id = %s", (s.conn_id,))
    cli.calls.clear()
    run_jobs()
    blocked = s.get(dep)
    assert blocked["status"] == "approved" and blocked["attempts"][0]["status"] == "blocked"
    assert {v["code"] for v in blocked["attempts"][0]["preflight"]["violations"]} == {
        "CONNECTION_NOT_CONNECTED"
    }
    assert code(s.execute(dep)) == "GATE_VIOLATION"  # the API refuses too while the connection is down
    owner.execute("UPDATE sf_connections SET status = 'connected' WHERE id = %s", (s.conn_id,))
    assert s.execute(dep).status_code == 202
    run_jobs()
    assert s.get(dep)["status"] == "succeeded"


def test_double_execution_is_refused(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    assert s.execute(dep).status_code == 202
    assert code(s.execute(dep)) == "EXECUTION_ALREADY_QUEUED"
    for role in ("QA", "VIEWER"):
        assert s.execute(dep, role).status_code == 403
    run_jobs()
    assert s.get(dep)["status"] == "succeeded"
    assert code(s.execute(dep)) == "DEPLOYMENT_NOT_APPROVED"  # a succeeded deployment can never run again


def test_failed_remote_deploy_records_components_and_needs_a_fresh_approval(
    api: Api, sf: FakeSalesforce, cli: FakeCli
) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    cli.report_script = [FAILED_REPORT]
    s.execute(dep)
    run_jobs()
    final = s.get(dep)
    assert final["status"] == "failed" and final["failure_code"] == "DEPLOY_FAILED"
    comp = final["attempts"][0]["components"][0]
    assert comp["status"] == "failed" and comp["problem"] == "Invalid topic reference"
    assert code(s.execute(dep)) == "DEPLOYMENT_NOT_APPROVED"  # never retried with the old approval
    assert s.create().status_code == 201  # a new request (and approval) is the only way forward


def test_start_failure_fails_without_polling(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    cli.deploy_start_ok = False
    s.execute(dep)
    cli.calls.clear()
    run_jobs()
    assert (
        s.get(dep)["failure_code"] == "DEPLOY_START_FAILED" and "project deploy report" not in cli.commands()
    )


# ───────────────────────── crash safety / reconciliation ─────────────────────────


def make_due(owner, org: str) -> None:
    owner.execute(
        "UPDATE jobs SET run_after = now() WHERE organization_id = %s AND status = 'queued'", (org,)
    )


def test_slow_remote_deploy_is_handed_to_the_reconciler(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    cli.report_script = [{"status": "InProgress"}, {"status": "InProgress"}]
    s.execute(dep)
    run_jobs()
    mid = s.get(dep)
    assert mid["status"] == "deploying" and mid["attempts"][0]["status"] == "running"
    assert mid["attempts"][0]["sf_deploy_job_id"] == START_JOB_ID
    assert (
        code(post(api, team, "DEVELOPER", f"/deployments/{dep['id']}/reconcile"))
        == "RECONCILE_ALREADY_QUEUED"
    )
    assert code(s.execute(dep)) == "DEPLOYMENT_NOT_APPROVED"
    make_due(owner, team.org)
    run_jobs()  # reconcile #1: still in progress -> schedules another
    assert s.get(dep)["status"] == "deploying"
    cli.calls.clear()
    make_due(owner, team.org)
    run_jobs()  # reconcile #2: Salesforce says it finished
    assert s.get(dep)["status"] == "succeeded"
    assert not {"project deploy start", "project deploy quick"} & set(cli.commands()), (
        "reconcile only asks, never re-deploys"
    )


def test_crash_after_remote_start_is_settled_by_asking_salesforce(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    started: list[str] = []

    def boom(argv: list[str]):
        started.append(" ".join(argv[1:4]))
        if argv[1:4] == ["project", "deploy", "report"]:
            raise RuntimeError("worker lost its mind")

    cli.on_call = boom
    s.execute(dep)
    run_jobs()
    assert (
        s.get(dep)["status"] == "deploying"
    )  # remote id known -> handed to the reconciler; NOT failed, NOT re-run
    cli.on_call = None
    make_due(owner, team.org)
    run_jobs()
    assert s.get(dep)["status"] == "succeeded"
    assert cli.commands().count("project deploy start") == 1, "exactly one deploy was ever started"


def test_crash_before_remote_start_fails_safely_without_retry(
    api: Api, sf: FakeSalesforce, cli: FakeCli
) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()

    def boom(argv: list[str]):
        if argv[1:3] == ["org", "login"]:
            raise RuntimeError("disk full")

    cli.on_call = boom
    s.execute(dep)
    run_jobs()
    final = s.get(dep)
    assert final["status"] == "failed" and final["failure_code"] == "EXECUTION_ABORTED"
    assert not runner.run_once("t"), "a deploy job is never automatically retried"


def test_manual_reconcile_of_an_orphaned_deployment(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    s.execute(dep)
    run_jobs()
    assert s.get(dep)["status"] == "succeeded"
    # simulate a worker that died right after the remote start: running attempt, deploying, job failed by the reaper
    owner.execute("SET session_replication_role = replica")
    owner.execute(
        "UPDATE deployments SET status = 'deploying', completed_at = NULL WHERE id = %s", (dep["id"],)
    )
    owner.execute(
        "UPDATE deployment_attempts SET status = 'running', finished_at = NULL WHERE deployment_id = %s",
        (dep["id"],),
    )
    owner.execute("UPDATE jobs SET status = 'failed' WHERE job_type = 'deployment.execute'")
    owner.execute("SET session_replication_role = origin")
    assert post(api, team, "VIEWER", f"/deployments/{dep['id']}/reconcile").status_code == 403
    assert post(api, team, "DEVELOPER", f"/deployments/{dep['id']}/reconcile").status_code == 202
    run_jobs()
    assert s.get(dep)["status"] == "succeeded"


def test_reaper_hands_a_lost_deploy_job_to_the_reconciler(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    s.execute(dep)
    run_jobs()
    assert s.get(dep)["status"] == "succeeded"
    # the worker "died" after the remote start: deploying, attempt running, job still marked running with a stale heartbeat
    owner.execute("SET session_replication_role = replica")
    owner.execute(
        "UPDATE deployments SET status = 'deploying', completed_at = NULL WHERE id = %s", (dep["id"],)
    )
    owner.execute(
        "UPDATE deployment_attempts SET status = 'running', finished_at = NULL WHERE deployment_id = %s",
        (dep["id"],),
    )
    owner.execute(
        "UPDATE jobs SET status = 'running', heartbeat_at = now() - interval '2 hours', finished_at = NULL "
        "WHERE job_type = 'deployment.execute'"
    )
    owner.execute("SET session_replication_role = origin")
    assert runner.reap_stale() == 1
    queued = owner.execute(
        "SELECT job_type FROM jobs WHERE status = 'queued' AND organization_id = %s", (team.org,)
    ).fetchall()
    assert [r[0] for r in queued] == ["deployment.reconcile"]
    assert runner.reap_stale() == 0  # idempotent: nothing more to reap, and no duplicate reconcile is created
    cli.calls.clear()
    run_jobs()
    assert s.get(dep)["status"] == "succeeded"
    assert not {"project deploy start", "project deploy quick"} & set(cli.commands())


def test_facts_changed_during_the_org_round_trip_are_caught_under_the_row_lock(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pre-flight passed twice, then the approver is demoted *while the worker talks to Salesforce*."""
    from agentforge.modules.salesforce import runtime

    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    s.execute(dep)
    real = runtime.persist_refresh

    def demote_then_continue(*a: Any, **k: Any) -> Any:
        demote(owner, team, "ADMIN", "VIEWER")
        return real(*a, **k)

    monkeypatch.setattr(runtime, "persist_refresh", demote_then_continue)
    cli.calls.clear()
    run_jobs()
    got = s.get(dep)
    assert got["failure_code"] == "APPROVER_NO_LONGER_AUTHORIZED"
    assert "project deploy start" not in cli.commands()


def test_ambiguous_start_is_reported_as_unknown_not_as_a_plain_failure(
    api: Api, sf: FakeSalesforce, cli: FakeCli
) -> None:
    from agentforge.integrations.salesforce.cli import CliResult

    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    cli.on_call = lambda argv: (
        CliResult(1, "", "", timed_out=True) if "start" in argv and "deploy" in argv else None
    )
    s.execute(dep)
    run_jobs()
    got = s.get(dep)
    assert got["status"] == "failed" and got["failure_code"] == "DEPLOY_STATE_UNKNOWN"


def test_evidence_is_frozen_once_submitted(api: Api, sf: FakeSalesforce, cli: FakeCli, owner) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    d = s.create().json()
    post(api, team, "DEVELOPER", f"/deployments/{d['id']}/submit")
    # point the frozen evidence at a different validation run of the same tenant (any other run will do)
    other = owner.execute(
        "SELECT v.id FROM validation_runs v, deployments d WHERE d.id = %s AND v.organization_id = d.organization_id "
        "AND v.id IS DISTINCT FROM d.validation_run_id LIMIT 1",
        (d["id"],),
    ).fetchone()
    assert other is not None
    with pytest.raises(Exception, match="frozen"):
        owner.execute("UPDATE deployments SET validation_run_id = %s WHERE id = %s", (other[0], d["id"]))


def test_client_idempotency_keys_cannot_collide_with_system_keys(
    api: Api, sf: FakeSalesforce, cli: FakeCli
) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    dep = s.approved()
    r = api.post(
        f"/deployments/{dep['id']}/execute",
        team["DEVELOPER"],
        team.org,
        headers={"Idempotency-Key": f"reconcile:{dep['id']}:1"},
    )
    assert r.status_code == 202
    run_jobs()
    assert s.get(dep)["status"] == "succeeded"


# ───────────────────────── database guards (defence in depth) ─────────────────────────


def test_database_refuses_to_bypass_the_approval(api: Api, sf: FakeSalesforce, cli: FakeCli, owner) -> None:
    team = Team(api)
    s = Sandbox(api, team, sf)
    d = s.create().json()
    with pytest.raises(Exception, match=r"illegal deployment transition|no approval bound"):
        owner.execute("UPDATE deployments SET status = 'approved' WHERE id = %s", (d["id"],))
    with pytest.raises(Exception, match="immutable"):
        owner.execute("UPDATE deployments SET package_checksum = %s WHERE id = %s", ("0" * 64, d["id"]))
    post(api, team, "DEVELOPER", f"/deployments/{d['id']}/submit")
    post(api, team, "ADMIN", f"/deployments/{d['id']}/approve", json={})
    with pytest.raises(Exception, match="append-only"):
        owner.execute(
            "UPDATE approvals SET sf_org_id = '00D000000000000AAA' WHERE deployment_id = %s", (d["id"],)
        )
    with pytest.raises(Exception, match="append-only"):
        owner.execute("DELETE FROM approvals WHERE deployment_id = %s", (d["id"],))
    with pytest.raises(Exception, match="never deleted"):
        owner.execute("DELETE FROM deployments WHERE id = %s", (d["id"],))


# ───────────────────────── tenant isolation ─────────────────────────


def test_deployments_are_tenant_isolated(api: Api, sf: FakeSalesforce, cli: FakeCli) -> None:
    a, b = Team(api), Team(api)
    s = Sandbox(api, a, sf)
    dep = s.approved()
    assert api.get(f"/deployments/{dep['id']}", b.owner, b.org).status_code == 404
    assert api.get("/deployments", b.owner, b.org).json() == []
    actions: tuple[tuple[str, str, dict[str, str] | None], ...] = (
        ("submit", "DEVELOPER", None),
        ("approve", "ADMIN", {}),
        ("reject", "ADMIN", {"comments": "nope nope"}),
        ("revoke", "ADMIN", {"reason": "nope nope"}),
        ("execute", "DEVELOPER", None),
        ("reconcile", "DEVELOPER", None),
    )
    for action, role, body in actions:  # every caller holds the permission, so only tenancy can say no
        kw = {"json": body} if body is not None else {}
        r = api.post(f"/deployments/{dep['id']}/{action}", b[role], b.org, **kw)
        assert r.status_code == 404, (action, r.status_code)
    r = api.post(
        f"/projects/{s.project['id']}/deployments", b["DEVELOPER"], b.org, json={"package_id": s.pkg["id"]}
    )
    assert r.status_code == 404
    assert [d["id"] for d in api.get("/deployments", a.owner, a.org).json()] == [dep["id"]]
    assert api.get("/deployments?status=succeeded", a.owner, a.org).json() == []


# ───────────────────────── production ─────────────────────────


class ProdPipeline:
    """Sandbox deploy + passing agent tests → production connection. Switches the fake's org identity as needed."""

    def __init__(self, api: Api, team: Team, sf: FakeSalesforce, cli: FakeCli) -> None:
        self.api, self.team, self.sf, self.cli = api, team, sf, cli
        client = team.client("Prod Client")
        self.sbx = team.connect(sf, client, "sandbox", "Sbx")
        sf.org_id, sf.is_sandbox = PROD_ORG, False
        self.prod = team.connect(sf, client, "production", "Prod")
        self.use("sandbox")
        r = post(
            api,
            team,
            "ARCHITECT",
            "/projects",
            json={"client_id": client, "connection_id": self.sbx["id"], "name": "Prod Copilot"},
        )
        assert r.status_code == 201, r.text
        self.project = {**r.json(), "connection": self.sbx}
        self.spec = team.approved_spec(sf, self.project)
        self.pkg = team.package(sf, self.project, self.spec)
        validate(api, team, self.pkg, "static")
        validate(api, team, self.pkg, "cli_agent_validate", self.sbx["id"])
        self.test_run_id = ""

    def use(self, env: str) -> None:
        self.sf.org_id, self.sf.is_sandbox = (SBX_ORG, True) if env == "sandbox" else (PROD_ORG, False)

    def request(self, connection_id: str, role: str = "DEVELOPER"):
        return post(
            self.api,
            self.team,
            role,
            f"/projects/{self.project['id']}/deployments",
            json={"package_id": self.pkg["id"], "connection_id": connection_id},
        )

    def deploy(self, connection_id: str) -> dict:
        r = self.request(connection_id)
        assert r.status_code == 201, r.text
        d = r.json()
        assert post(self.api, self.team, "DEVELOPER", f"/deployments/{d['id']}/submit").status_code == 200
        r = post(self.api, self.team, "ADMIN", f"/deployments/{d['id']}/approve", json={})
        assert r.status_code == 200, r.text
        return r.json()

    def sandbox_deployed_and_tested(self) -> None:
        d = self.deploy(self.sbx["id"])
        assert post(self.api, self.team, "DEVELOPER", f"/deployments/{d['id']}/execute").status_code == 202
        run_jobs()
        got = self.api.get(f"/deployments/{d['id']}", self.team["VIEWER"], self.team.org).json()
        assert got["status"] == "succeeded"
        assert post(self.api, self.team, "QA", f"/specs/{self.spec['id']}/tests/generate").status_code == 202
        run_jobs()
        r = post(
            self.api,
            self.team,
            "QA",
            f"/packages/{self.pkg['id']}/test-runs",
            json={"connection_id": self.sbx["id"]},
        )
        assert r.status_code == 202, r.text
        run_jobs()
        run = self.api.get(f"/test-runs/{r.json()['id']}", self.team["VIEWER"], self.team.org).json()
        assert run["status"] == "passed", run
        self.test_run_id = run["id"]

    def enable_production(self) -> None:
        pol = {"production_deployments_enabled": True}
        assert (
            self.api.patch(
                f"/organizations/{self.team.org}/policy", self.team.owner, self.team.org, json=pol
            ).status_code
            == 200
        )
        r = self.api.patch(
            f"/salesforce/connections/{self.prod['id']}",
            self.team.owner,
            self.team.org,
            json={"deploy_enabled": True},
        )
        assert r.status_code == 200, r.text

    def check_only_validation(self) -> dict:
        self.use("production")
        return validate(self.api, self.team, self.pkg, "cli_deploy_validate", self.prod["id"])


def test_production_requires_every_safeguard_before_it_can_even_be_requested(
    api: Api, sf: FakeSalesforce, cli: FakeCli
) -> None:
    team = Team(api)
    pp = ProdPipeline(api, team, sf, cli)
    pp.use("production")
    r = pp.request(pp.prod["id"])
    assert r.status_code == 409
    assert violation_codes(r) >= {
        "PRODUCTION_DISABLED_BY_POLICY",
        "PRODUCTION_CONNECTION_NOT_ENABLED",
        "PRODUCTION_VALIDATION_MISSING",
        "PRODUCTION_TESTS_MISSING",
    }
    pp.use("sandbox")
    pp.sandbox_deployed_and_tested()
    pp.use("production")
    assert violation_codes(pp.request(pp.prod["id"])) == {
        "PRODUCTION_DISABLED_BY_POLICY",
        "PRODUCTION_CONNECTION_NOT_ENABLED",
        "PRODUCTION_VALIDATION_MISSING",
    }
    pp.enable_production()
    assert violation_codes(pp.request(pp.prod["id"])) == {"PRODUCTION_VALIDATION_MISSING"}
    pp.check_only_validation()
    assert pp.request(pp.prod["id"]).status_code == 201


def test_production_quick_deploys_the_validated_job_after_independent_approval(
    api: Api, sf: FakeSalesforce, cli: FakeCli
) -> None:
    team = Team(api)
    pp = ProdPipeline(api, team, sf, cli)
    pp.sandbox_deployed_and_tested()
    pp.enable_production()
    pp.check_only_validation()
    dep = pp.deploy(pp.prod["id"])
    assert (
        dep["validation_run_id"] and dep["test_run_id"] == pp.test_run_id and dep["org_type"] == "production"
    )
    assert (
        dep["approval"]["validation_run_id"] == dep["validation_run_id"]
        and dep["approval"]["sf_org_id"] == PROD_ORG
    )
    assert post(api, team, "DEVELOPER", f"/deployments/{dep['id']}/execute").status_code == 202
    cli.calls.clear()
    run_jobs()
    final = api.get(f"/deployments/{dep['id']}", team["VIEWER"], team.org).json()
    assert final["status"] == "succeeded" and final["attempts"][0]["mode"] == "quick"
    assert cli.commands() == [
        "--version",
        "org login access-token",
        "project deploy quick",
        "project deploy report",
    ]
    q = cli.calls[2].argv
    assert q[q.index("--job-id") + 1] == FAKE_JOB_ID and "--async" in q and "--source-dir" not in q
    assert final["attempts"][0]["sf_deploy_job_id"] == QUICK_JOB_ID


def test_production_self_approval_is_always_denied_even_when_policy_allows_it(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    pp = ProdPipeline(api, team, sf, cli)
    pp.sandbox_deployed_and_tested()
    pp.enable_production()
    pp.check_only_validation()
    api.patch(f"/organizations/{team.org}/policy", team.owner, team.org, json={"allow_self_approval": True})
    d = pp.request(pp.prod["id"]).json()
    post(api, team, "DEVELOPER", f"/deployments/{d['id']}/submit")
    demote(owner, team, "DEVELOPER", "ADMIN")
    r = post(api, team, "DEVELOPER", f"/deployments/{d['id']}/approve", json={})
    assert r.status_code == 409 and "SELF_APPROVAL_FORBIDDEN" in violation_codes(r)


def test_production_gates_are_rechecked_by_the_worker_and_are_recoverable(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    pp = ProdPipeline(api, team, sf, cli)
    pp.sandbox_deployed_and_tested()
    pp.enable_production()
    val = pp.check_only_validation()
    dep = pp.deploy(pp.prod["id"])
    policy = f"/organizations/{team.org}/policy"
    conn = f"/salesforce/connections/{pp.prod['id']}"

    def execute():
        return post(api, team, "DEVELOPER", f"/deployments/{dep['id']}/execute")

    def get() -> dict:
        return api.get(f"/deployments/{dep['id']}", team["VIEWER"], team.org).json()

    # 1. policy switched off after the job was queued -> the worker still refuses; approval survives
    assert execute().status_code == 202
    api.patch(policy, team.owner, team.org, json={"production_deployments_enabled": False})
    cli.calls.clear()
    run_jobs()
    g = get()
    assert g["status"] == "approved" and cli.calls == []
    assert "PRODUCTION_DISABLED_BY_POLICY" in {v["code"] for v in g["attempts"][0]["preflight"]["violations"]}
    api.patch(policy, team.owner, team.org, json={"production_deployments_enabled": True})

    # 2. validation went stale (older than the freshness window)
    owner.execute(
        "UPDATE validation_runs SET finished_at = %s WHERE id = %s",
        (datetime.now(UTC) - timedelta(days=5), val["id"]),
    )
    assert code(execute()) == "GATE_VIOLATION"
    assert "PRODUCTION_VALIDATION_STALE" in {b["code"] for b in get()["blockers"]}
    owner.execute("UPDATE validation_runs SET finished_at = now() WHERE id = %s", (val["id"],))

    # 3. deploy flag removed from the connection
    api.patch(conn, team.owner, team.org, json={"deploy_enabled": False})
    assert "PRODUCTION_CONNECTION_NOT_ENABLED" in {b["code"] for b in get()["blockers"]}
    api.patch(conn, team.owner, team.org, json={"deploy_enabled": True})

    # 4. everything restored -> the same approval still works
    assert get()["blockers"] == []
    assert execute().status_code == 202
    run_jobs()
    assert get()["status"] == "succeeded"


def test_bound_validation_for_another_package_cannot_be_swapped_in(
    api: Api, sf: FakeSalesforce, cli: FakeCli, owner
) -> None:
    team = Team(api)
    pp = ProdPipeline(api, team, sf, cli)
    pp.sandbox_deployed_and_tested()
    pp.enable_production()
    val = pp.check_only_validation()
    dep = pp.deploy(pp.prod["id"])
    post(api, team, "DEVELOPER", f"/deployments/{dep['id']}/execute")
    # someone rewrites the bound validation run to describe a different package: the worker must notice
    owner.execute("UPDATE validation_runs SET package_checksum = %s WHERE id = %s", ("f" * 64, val["id"]))
    cli.calls.clear()
    run_jobs()
    final = api.get(f"/deployments/{dep['id']}", team["VIEWER"], team.org).json()
    assert final["status"] == "failed" and final["failure_code"] == "PRODUCTION_VALIDATION_CHECKSUM_MISMATCH"
    assert cli.calls == []


def test_start_job_id_constant_is_used() -> None:
    assert START_JOB_ID.startswith("0Af")

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from agentforge.core.db import scoped_session
from agentforge.worker import runner

from .api_helpers import Api, Team
from .fakes.salesforce import FakeSalesforce

pytestmark = pytest.mark.db


def _run_jobs(n: int = 1) -> None:
    for _ in range(n):
        assert runner.run_once("test-worker")


def test_discovery_job_end_to_end(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    conn = team.connect(sf, team.client())
    r = api.post(
        f"/salesforce/connections/{conn['id']}/discover",
        team["ARCHITECT"],
        team.org,
        json={"extra_objects": ["Contract"]},
    )
    assert r.status_code == 202 and r.json()["status"] == "queued"
    job_id = r.json()["id"]
    assert (
        api.get(f"/salesforce/connections/{conn['id']}/inventory", team.owner, team.org).status_code == 404
    )  # none yet
    _run_jobs()
    job = api.get(f"/jobs/{job_id}", team["VIEWER"], team.org).json()
    assert job["status"] == "completed" and job["result"]["status"] == "complete"
    inv = api.get(f"/salesforce/connections/{conn['id']}/inventory", team["VIEWER"], team.org).json()
    assert [o["name"] for o in inv["objects"]] == ["Account", "Opportunity", "Task", "Contract"]
    assert inv["flows"][0]["name"] == "Create_Task_Flow" and inv["apex_actions"][0]["name"] == "GetDeal"
    assert inv["permission_sets"][0]["name"] == "Sales_Cloud_User"
    # provenance on every item (FR-009)
    prov = inv["objects"][0]["provenance"]
    assert prov["source_org"] == sf.org_id and prov["api_version"] == "68.0" and prov["discovered_at"]
    assert inv["agentforce"]["status"] == "ready" and inv["agentforce"]["adapter_family"] == "v68_plus"
    assert inv["status"] == "complete" and inv["warnings"] == []
    events = api.get(f"/jobs/{job_id}/events", team["VIEWER"], team.org).json()
    assert [e["message"] for e in events] == ["Discovery started", "Discovery finished"]
    # metadata only: no record-data endpoints were touched
    paths = {r.url.path for r in sf.requests}
    assert not any("/sobjects/Account/" in p and not p.endswith("describe") for p in paths)
    assert all("FROM Account" not in str(r.url) for r in sf.requests)


def test_partial_discovery_is_reported_honestly(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    conn = team.connect(sf, team.client())
    sf.fail_describe, sf.agentforce_signals = {"Task"}, ()
    api.post(f"/salesforce/connections/{conn['id']}/discover", team["ARCHITECT"], team.org)
    _run_jobs()
    inv = api.get(f"/salesforce/connections/{conn['id']}/inventory", team.owner, team.org).json()
    assert inv["status"] == "partial" and "Task" not in [o["name"] for o in inv["objects"]]
    assert any("describe Task failed" in w for w in inv["warnings"])
    assert inv["agentforce"]["status"] == "not_detected"


def test_discovery_persists_a_refreshed_token(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    conn = team.connect(sf, team.client())
    sf.expire_access_token()
    api.post(f"/salesforce/connections/{conn['id']}/discover", team["ARCHITECT"], team.org)
    _run_jobs()
    assert sf.refreshes == 1
    from sqlalchemy import select

    from agentforge.db.models import SfConnection
    from agentforge.modules.salesforce import vault

    with scoped_session(org_id=uuid.UUID(team.org), user_id=None) as ts:
        row = ts.session.execute(select(SfConnection)).scalar_one()
        assert vault.open_(row.id, row.token_envelope).access_token == "at-refreshed-1"


def test_revoked_credentials_fail_discovery_permanently_and_expire_the_connection(
    api: Api, sf: FakeSalesforce
) -> None:
    team = Team(api)
    conn = team.connect(sf, team.client())
    sf.expire_access_token()
    sf.refresh_token = "rotated-away"
    job_id = api.post(f"/salesforce/connections/{conn['id']}/discover", team["ARCHITECT"], team.org).json()[
        "id"
    ]
    _run_jobs()
    job = api.get(f"/jobs/{job_id}", team.owner, team.org).json()
    assert job["status"] == "failed" and job["error"]["code"] == "SF_AUTH" and job["attempts"] == 1
    assert (
        api.get(f"/salesforce/connections/{conn['id']}", team.owner, team.org).json()["status"] == "expired"
    )


def test_idempotency_key_returns_the_same_job(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    conn = team.connect(sf, team.client())
    h = {"Idempotency-Key": "disc-1"}
    a = api.post(
        f"/salesforce/connections/{conn['id']}/discover", team["ARCHITECT"], team.org, headers=h
    ).json()
    b = api.post(
        f"/salesforce/connections/{conn['id']}/discover", team["ARCHITECT"], team.org, headers=h
    ).json()
    assert a["id"] == b["id"]
    with scoped_session(org_id=uuid.UUID(team.org), user_id=None) as ts:
        assert ts.session.execute(text("SELECT count(*) FROM jobs")).scalar_one() == 1


def _insert_job(org: str, job_type: str, *, safe: bool, max_attempts: int = 3) -> str:
    with scoped_session(org_id=uuid.UUID(org), user_id=None) as ts:
        return str(
            ts.session.execute(
                text(
                    "INSERT INTO jobs (organization_id, job_type, safe_to_requeue, max_attempts) "
                    "VALUES (:o, :t, :s, :m) RETURNING id"
                ),
                {"o": org, "t": job_type, "s": safe, "m": max_attempts},
            ).scalar_one()
        )


def test_retryable_error_requeues_with_backoff_until_attempts_are_exhausted(api: Api, owner) -> None:
    team = Team(api)
    runner._REGISTRY["test.flaky"] = lambda ctx: (_ for _ in ()).throw(
        runner.RetryableJobError("blip", delay_seconds=0)
    )
    jid = _insert_job(team.org, "test.flaky", safe=True, max_attempts=2)
    assert runner.run_once("w")
    assert owner.execute("SELECT status, attempts FROM jobs WHERE id=%s", (jid,)).fetchone() == ("queued", 1)
    assert runner.run_once("w")
    status, attempts, err = owner.execute(
        "SELECT status, attempts, error FROM jobs WHERE id=%s", (jid,)
    ).fetchone()
    assert (status, attempts) == ("failed", 2) and err["code"] == "JOB_ERROR"


def test_unsafe_job_types_are_never_retried_after_a_crash(api: Api, owner) -> None:
    team = Team(api)
    runner._REGISTRY["test.crash"] = lambda ctx: 1 / 0
    jid = _insert_job(team.org, "test.crash", safe=False)
    assert runner.run_once("w")
    status, err = owner.execute("SELECT status, error FROM jobs WHERE id=%s", (jid,)).fetchone()
    assert status == "failed" and err["needs_reconciliation"] is True


def test_secrets_in_job_errors_are_redacted(api: Api, owner) -> None:
    team = Team(api)
    runner._REGISTRY["test.leak"] = lambda ctx: (_ for _ in ()).throw(
        runner.PermanentJobError("boom Authorization: Bearer abcdefghijklmnop1234", code="X")
    )
    jid = _insert_job(team.org, "test.leak", safe=True)
    runner.run_once("w")
    err = owner.execute("SELECT error FROM jobs WHERE id=%s", (jid,)).fetchone()[0]
    assert "abcdefghijklmnop1234" not in str(err)


def test_job_visibility_and_cancel_rules(api: Api, sf: FakeSalesforce) -> None:
    a, b = Team(api), Team(api)
    conn = a.connect(sf, a.client())
    job_id = api.post(f"/salesforce/connections/{conn['id']}/discover", a["ARCHITECT"], a.org).json()["id"]
    assert api.get(f"/jobs/{job_id}", b.owner, b.org).status_code == 404
    assert api.post(f"/jobs/{job_id}/cancel", a["VIEWER"], a.org).status_code == 403
    assert api.post(f"/jobs/{job_id}/cancel", a["QA"], a.org).json()["status"] == "cancelled"
    assert api.post(f"/jobs/{job_id}/cancel", a["QA"], a.org).status_code == 409
    assert runner.run_once("w") is False  # cancelled jobs are never claimed


def test_worker_claims_each_job_once_across_workers(api: Api, sf: FakeSalesforce) -> None:
    team = Team(api)
    conn = team.connect(sf, team.client())
    for i in range(3):
        api.post(
            f"/salesforce/connections/{conn['id']}/discover",
            team["ARCHITECT"],
            team.org,
            headers={"Idempotency-Key": f"k{i}"},
        )
    claimed = [runner.claim(f"w{i}") for i in range(5)]
    ids = [c["id"] for c in claimed if c]
    assert len(ids) == 3 and len(set(ids)) == 3


def test_stale_running_jobs_are_requeued_or_failed_for_reconciliation(api: Api, owner) -> None:
    team = Team(api)
    with scoped_session(org_id=uuid.UUID(team.org), user_id=None) as ts:
        for jt in ("salesforce.discovery", "deployment.execute"):
            ts.session.execute(
                text(
                    "INSERT INTO jobs (organization_id, job_type, status, heartbeat_at, attempts, safe_to_requeue) "
                    "VALUES (:o, :t, 'running', now() - interval '2 hours', 1, :s)"
                ),
                {"o": team.org, "t": jt, "s": jt == "salesforce.discovery"},
            )
    assert runner.reap_stale() == 2
    rows = dict(owner.execute("SELECT job_type, status FROM jobs").fetchall())
    assert rows == {"salesforce.discovery": "queued", "deployment.execute": "failed"}
    err = owner.execute("SELECT error FROM jobs WHERE job_type='deployment.execute'").fetchone()[0]
    assert err["code"] == "LOST_WORKER" and err["needs_reconciliation"] is True

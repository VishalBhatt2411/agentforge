"""testing.generate_tests / testing.run_tests. Tests can change data, so they are refused for production at every layer."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from agentforge.core.errors import AgentForgeError
from agentforge.db.models import AgentSpecRow, Package, SfConnection, TestCase, TestRun
from agentforge.domain.enums import JobType, OrgType
from agentforge.domain.spec import AgentSpec
from agentforge.integrations.salesforce import cli
from agentforge.modules.audit import service as audit
from agentforge.modules.salesforce import runtime
from agentforge.modules.testing import generator
from agentforge.worker.handlers.validation import read_verified_package
from agentforge.worker.runner import JobContext, PermanentJobError, register

SPEC_FILE = "agentforge-tests.yaml"


@register(JobType.GENERATE_TESTS)
def run_generate_tests(ctx: JobContext) -> dict[str, Any]:
    spec_id = uuid.UUID(ctx.payload["spec_id"])
    with ctx.scoped() as ts:
        row = ts.session.execute(select(AgentSpecRow).where(AgentSpecRow.id == spec_id)).scalar_one_or_none()
        if row is None or row.status != "approved":
            raise PermanentJobError("The spec is not approved.", code="SPEC_NOT_APPROVED")
        spec = AgentSpec.model_validate(row.spec_json)
        project_id = row.project_id
        latest = ts.session.execute(
            select(func.max(TestCase.version)).where(TestCase.spec_id == spec_id)
        ).scalar_one()
        existing = (
            [
                {"test_name": c.test_name, "test_type": c.test_type, "definition": c.definition}
                for c in ts.session.execute(
                    select(TestCase).where(TestCase.spec_id == spec_id, TestCase.version == latest)
                ).scalars()
            ]
            if latest
            else []
        )
    cases = generator.generate_cases(spec)
    same = bool(existing) and generator.cases_digest(
        sorted(existing, key=lambda c: c["test_name"])
    ) == generator.cases_digest(sorted(cases, key=lambda c: c["test_name"]))
    version = latest if same else (latest or 0) + 1
    if not same:
        with ctx.scoped() as ts:
            for c in cases:
                ts.session.add(
                    TestCase(
                        organization_id=ctx.org_id,
                        project_id=project_id,
                        spec_id=spec_id,
                        version=version,
                        test_name=c["test_name"],
                        test_type=c["test_type"],
                        definition=c["definition"],
                    )
                )
            audit.record(
                ts.session,
                org_id=ctx.org_id,
                actor_id=ctx.user_id,
                event_type="tests.generated",
                target_type="agent_spec",
                target_id=spec_id,
                payload={"version": version, "count": len(cases), "generator": generator.GENERATOR_VERSION},
            )
    ctx.event("Test cases ready", data={"version": version, "count": len(cases), "reused": same})
    return {"version": version, "count": len(cases), "reused": same}


def _finish(
    ctx: JobContext, run_id: uuid.UUID, *, status: str, results: dict[str, Any], sf_run_id: str | None = None
) -> None:
    with ctx.scoped() as ts:
        run = ts.session.execute(select(TestRun).where(TestRun.id == run_id)).scalar_one()
        run.status, run.results, run.finished_at = status, results, datetime.now(UTC)
        if sf_run_id:
            run.sf_run_id = sf_run_id
        audit.record(
            ts.session,
            org_id=ctx.org_id,
            actor_id=ctx.user_id,
            event_type="tests.completed",
            target_type="test_run",
            target_id=run_id,
            payload={
                "status": status,
                "checksum": run.package_checksum,
                "org_type": run.org_type,
                "total": results.get("total"),
                "failed": results.get("failed"),
            },
        )


@register(JobType.RUN_TESTS)
def run_agent_tests(ctx: JobContext) -> dict[str, Any]:
    run_id = uuid.UUID(ctx.payload["test_run_id"])
    try:
        return _run(ctx, run_id)
    except PermanentJobError as exc:
        _finish(ctx, run_id, status="error", results={"error": {"code": exc.code, "message": str(exc)}})
        raise
    except AgentForgeError as exc:
        _finish(ctx, run_id, status="error", results={"error": {"code": exc.code, "message": exc.message}})
        raise PermanentJobError(exc.message, code=exc.code) from exc


def _run(ctx: JobContext, run_id: uuid.UUID) -> dict[str, Any]:
    with ctx.scoped() as ts:
        run = ts.session.execute(select(TestRun).where(TestRun.id == run_id)).scalar_one_or_none()
        if run is None:
            raise PermanentJobError("Test run not found.", code="INPUT_NOT_FOUND")
        pkg = ts.session.execute(select(Package).where(Package.id == run.package_id)).scalar_one()
        spec_row = ts.session.execute(select(AgentSpecRow).where(AgentSpecRow.id == pkg.spec_id)).scalar_one()
        name = AgentSpec.model_validate(spec_row.spec_json).agent.developer_name
        conn = runtime.ConnectionSnapshot.of(
            ts.session.execute(select(SfConnection).where(SfConnection.id == run.connection_id)).scalar_one()
        )
        latest = ts.session.execute(
            select(func.max(TestCase.version)).where(TestCase.spec_id == pkg.spec_id)
        ).scalar_one()
        cases = (
            [
                {"test_name": t.test_name, "test_type": t.test_type, "definition": t.definition}
                for t in ts.session.execute(
                    select(TestCase)
                    .where(TestCase.spec_id == pkg.spec_id, TestCase.version == latest)
                    .order_by(TestCase.test_name)
                ).scalars()
            ]
            if latest
            else []
        )
        run.status = "running"
        ts.session.expunge_all()
    if conn.org_type == OrgType.PRODUCTION.value:  # belt, braces and a DB CHECK constraint
        raise PermanentJobError("Agent tests never run in production.", code="NOT_ALLOWED_IN_PRODUCTION")
    if not cases:
        raise PermanentJobError("No test cases exist for this spec.", code="NO_TEST_CASES")

    files = read_verified_package(pkg)  # tamper check BEFORE any org contact
    session = runtime.establish(conn)
    runtime.persist_refresh(ctx, conn.id, session)
    ctx.event("Running agent tests", data={"cases": len(cases), "org_type": session.org_type.value})
    test_api_name = f"{name}_AgentForge_Tests"[:80]
    with cli.workspace(files, extra={SPEC_FILE: generator.spec_yaml(developer_name=name, cases=cases)}) as ws:
        login = cli.run_json(
            ws,
            cli.login_access_token(instance_url=session.instance_url, alias=ws.alias),
            access_token=session.access_token,
            timeout=120,
        )
        if not login.ok:
            raise PermanentJobError("The Salesforce CLI could not authenticate.", code="CLI_LOGIN_FAILED")
        create = cli.run_json(
            ws,
            cli.agent_test_create(
                alias=ws.alias, api_name=test_api_name, spec_file=SPEC_FILE, api_version=session.api_version
            ),
        )
        if not create.ok:
            _finish(
                ctx,
                run_id,
                status="error",
                results={"stage": "create", "message": create.message, "tail": create.raw_tail[-1500:]},
            )
            raise PermanentJobError("Creating the agent test failed.", code="TEST_CREATE_FAILED")
        outcome = cli.run_json(
            ws,
            cli.agent_test_run(
                alias=ws.alias, api_name=test_api_name, api_version=session.api_version, wait_minutes=30
            ),
        )
    parsed = generator.parse_results(outcome.result)
    if not outcome.ok or not parsed["recognised"]:
        _finish(
            ctx,
            run_id,
            status="failed" if not outcome.ok else "error",
            results={
                **parsed,
                "message": outcome.message or "Unrecognised test result format; not treated as a pass.",
                "tail": outcome.raw_tail[-1500:],
            },
        )
        return {"passed": False, "recognised": parsed["recognised"]}
    passed = parsed["failed"] == 0 and parsed["total"] > 0
    _finish(
        ctx,
        run_id,
        status="passed" if passed else "failed",
        results={**parsed, "generator": generator.GENERATOR_VERSION, "spec_format_verified": False},
        sf_run_id=str(outcome.result.get("runId") or "") or None,
    )
    ctx.event(
        "Agent tests finished", data={"passed": passed, "failed": parsed["failed"], "total": parsed["total"]}
    )
    return {"passed": passed, "total": parsed["total"], "failed": parsed["failed"]}

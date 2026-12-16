"""validation.static / validation.cli — evidence that a *specific package checksum* is sound (and, via the CLI, accepted by a real org)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from agentforge.core.errors import AgentForgeError
from agentforge.db.models import AgentSpecRow, Package, Project, SfConnection, ValidationRun
from agentforge.domain.checksum import package_checksum, sha256_hex
from agentforge.domain.enums import JobType, OrgType
from agentforge.domain.spec import AgentSpec
from agentforge.integrations.salesforce import cli
from agentforge.integrations.storage.local import StorageError, get_store
from agentforge.modules.audit import service as audit
from agentforge.modules.salesforce import runtime
from agentforge.modules.validation import static
from agentforge.worker.runner import JobContext, PermanentJobError, RetryableJobError, register


def _load(
    ctx: JobContext, run_id: uuid.UUID
) -> tuple[ValidationRun, Package, str, runtime.ConnectionSnapshot | None, str]:
    """Returns (run, package, developer_name, connection snapshot, project template family)."""
    with ctx.scoped() as ts:
        run = ts.session.execute(select(ValidationRun).where(ValidationRun.id == run_id)).scalar_one_or_none()
        if run is None:
            raise PermanentJobError("Validation run not found.", code="INPUT_NOT_FOUND")
        pkg = ts.session.execute(select(Package).where(Package.id == run.package_id)).scalar_one()
        spec = ts.session.execute(select(AgentSpecRow).where(AgentSpecRow.id == pkg.spec_id)).scalar_one()
        name = AgentSpec.model_validate(spec.spec_json).agent.developer_name
        conn = None
        if run.connection_id:
            c = ts.session.execute(
                select(SfConnection).where(SfConnection.id == run.connection_id)
            ).scalar_one_or_none()
            conn = runtime.ConnectionSnapshot.of(c) if c else None
        ts.session.expunge_all()
        project = ts.session.execute(select(Project).where(Project.id == run.project_id)).scalar_one()
        return run, pkg, name, conn, project.template_family


def recompute_package(pkg: Package) -> tuple[str | None, dict[str, bytes]]:
    """Read the package from storage and recompute its checksum. ``(None, {})`` when it cannot be read."""
    try:
        files = get_store().read_package(pkg.storage_prefix)
    except StorageError:
        return None, {}
    hashes = {p: sha256_hex(d) for p, d in files.items()}
    checksum = package_checksum(
        files=hashes, api_version=pkg.api_version, template_set=dict(pkg.template_set)
    )
    return checksum, files


def read_verified_package(pkg: Package) -> dict[str, bytes]:
    """Read from storage and PROVE the bytes still hash to the recorded checksum (tamper detection)."""
    checksum, files = recompute_package(pkg)
    if checksum is None:
        raise PermanentJobError("Package files are missing from storage.", code="PACKAGE_MISSING")
    if checksum != pkg.checksum:
        raise PermanentJobError("Stored package no longer matches its checksum.", code="PACKAGE_TAMPERED")
    return files


def _finish(
    ctx: JobContext,
    run_id: uuid.UUID,
    *,
    status: str,
    results: dict[str, Any],
    sf_job_id: str | None = None,
    package_status: str | None = None,
    event: str = "validation.completed",
) -> None:
    with ctx.scoped() as ts:
        run = ts.session.execute(select(ValidationRun).where(ValidationRun.id == run_id)).scalar_one()
        run.status, run.results, run.finished_at = status, results, datetime.now(UTC)
        if sf_job_id:
            run.sf_job_id = sf_job_id
        if package_status:
            pkg = ts.session.execute(select(Package).where(Package.id == run.package_id)).scalar_one()
            if pkg.status in ("generated", "valid", "invalid"):
                pkg.status = package_status
        audit.record(
            ts.session,
            org_id=ctx.org_id,
            actor_id=ctx.user_id,
            event_type=event,
            target_type="validation_run",
            target_id=run_id,
            payload={
                "kind": run.kind,
                "status": status,
                "checksum": run.package_checksum,
                "package_id": str(run.package_id),
                "sf_job_id": sf_job_id,
                "sf_org_id": run.sf_org_id,
            },
        )


@register(JobType.VALIDATE_STATIC)
def run_static_validation(ctx: JobContext) -> dict[str, Any]:
    run_id = uuid.UUID(ctx.payload["validation_run_id"])
    _run, pkg, name, _conn, _fam = _load(ctx, run_id)
    with ctx.scoped() as ts:
        ts.session.execute(
            select(ValidationRun).where(ValidationRun.id == run_id)
        ).scalar_one().status = "running"
    try:  # static validation must REPORT tampering/missing files as a failed check, not crash the job
        files = get_store().read_package(pkg.storage_prefix)
    except StorageError:
        files = {}
    checks = static.run_static(
        files=files,
        manifest=pkg.manifest,
        expected_checksum=pkg.checksum,
        developer_name=name,
        api_version=pkg.api_version,
        unverified_templates=pkg.unverified_templates,
    )
    summary = static.summarize(checks)
    _finish(
        ctx,
        run_id,
        status="passed" if summary["passed"] else "failed",
        results=summary,
        package_status="valid" if summary["passed"] else "invalid",
    )
    ctx.event("Static validation finished", data={"passed": summary["passed"], "failed": summary["failed"]})
    return {"passed": summary["passed"]}


@register(JobType.VALIDATE_CLI)
def run_cli_validation(ctx: JobContext) -> dict[str, Any]:
    run_id = uuid.UUID(ctx.payload["validation_run_id"])
    try:
        return _cli(ctx, run_id)
    except (PermanentJobError, RetryableJobError) as exc:
        if isinstance(exc, PermanentJobError):
            _finish(
                ctx,
                run_id,
                status="error",
                results={"error": {"code": exc.code, "message": str(exc)}},
                event="validation.errored",
            )
        raise
    except AgentForgeError as exc:
        _finish(
            ctx,
            run_id,
            status="error",
            results={"error": {"code": exc.code, "message": exc.message}},
            event="validation.errored",
        )
        raise PermanentJobError(exc.message, code=exc.code) from exc


def _cli(ctx: JobContext, run_id: uuid.UUID) -> dict[str, Any]:
    run, pkg, name, conn, _fam = _load(ctx, run_id)
    if conn is None:
        raise PermanentJobError("The validation has no connection.", code="CONNECTION_NOT_FOUND")
    kind = run.kind
    if kind == "cli_agent_validate" and conn.org_type == OrgType.PRODUCTION.value:
        raise PermanentJobError(
            "Agent validation never runs against production.", code="NOT_ALLOWED_IN_PRODUCTION"
        )
    with ctx.scoped() as ts:
        ts.session.execute(
            select(ValidationRun).where(ValidationRun.id == run_id)
        ).scalar_one().status = "running"
    files = read_verified_package(pkg)  # tamper check BEFORE any org contact
    session = runtime.establish(conn)  # refresh + live identity/env verification
    runtime.persist_refresh(ctx, conn.id, session)
    ctx.event("Running Salesforce CLI", data={"kind": kind, "org_type": conn.org_type})

    with cli.workspace(files) as ws:
        version_out = cli.get_runner().run(cli.cli_version(), cwd=ws.project, env=ws.env(), timeout=60)
        login = cli.run_json(
            ws,
            cli.login_access_token(instance_url=session.instance_url, alias=ws.alias),
            access_token=session.access_token,
            timeout=120,
        )
        if not login.ok:
            raise PermanentJobError("The Salesforce CLI could not authenticate.", code="CLI_LOGIN_FAILED")
        if kind == "cli_agent_validate":
            outcome = cli.run_json(
                ws, cli.agent_validate_bundle(alias=ws.alias, api_name=name, api_version=session.api_version)
            )
            sf_job_id = None
        else:
            level: cli.TestLevel = (
                "RunLocalTests" if conn.org_type == OrgType.PRODUCTION.value else "NoTestRun"
            )
            outcome = cli.run_json(
                ws,
                cli.deploy_validate(
                    alias=ws.alias,
                    source_dir="force-app",
                    api_version=session.api_version,
                    test_level=level,
                    wait_minutes=30,
                ),
            )
            sf_job_id = str(outcome.result.get("id") or "") or None
    results = {
        "validator": "cli-1",
        "kind": kind,
        "cli_version": (version_out.stdout or "").strip()[:200],
        "passed": outcome.ok,
        "message": outcome.message,
        "org_type": session.org_type.value,
        "sf_org_id": session.sf_org_id,
        "api_version": session.api_version,
        "summary": summarize_deploy_result(outcome.result),
        "tail": outcome.raw_tail[-1500:] if not outcome.ok else "",
    }
    if kind == "cli_deploy_validate" and outcome.ok and not sf_job_id:
        results["passed"] = False
        results["message"] = (
            "Validation succeeded but returned no job id; a quick deploy would be impossible."
        )
    _finish(
        ctx,
        run_id,
        status="passed" if results["passed"] else "failed",
        results=results,
        sf_job_id=sf_job_id if results["passed"] else None,
    )
    ctx.event("CLI validation finished", data={"passed": results["passed"]})
    return {"passed": results["passed"], "sf_job_id": sf_job_id}


def summarize_deploy_result(result: dict[str, Any]) -> dict[str, Any]:
    raw_details = result.get("details")
    details: dict[str, Any] = raw_details if isinstance(raw_details, dict) else {}
    failures = details.get("componentFailures") or []
    failures = failures if isinstance(failures, list) else [failures]
    return {
        "status": result.get("status"),
        "components_total": result.get("numberComponentsTotal"),
        "components_deployed": result.get("numberComponentsDeployed"),
        "component_errors": result.get("numberComponentErrors"),
        "problems": [
            {
                "component": f.get("fullName"),
                "type": f.get("componentType"),
                "problem": str(f.get("problem"))[:500],
            }
            for f in failures[:25]
            if isinstance(f, dict)
        ],
    }

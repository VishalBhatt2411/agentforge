"""generation.generate_artifacts — approved spec → deterministic, content-addressed package (FR-019…FR-023)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from agentforge.core.errors import AgentForgeError
from agentforge.db.models import AgentSpecRow, Artifact, GenerationRun, Package, Project, Template
from agentforge.domain.enums import JobType, ProjectStatus
from agentforge.domain.rules import MIN_SUPPORTED_API_MAJOR
from agentforge.domain.spec import AgentSpec
from agentforge.integrations.storage.local import get_store
from agentforge.modules.audit import service as audit
from agentforge.modules.projects.service import advance_project
from agentforge.templates import builder
from agentforge.templates.registry import load_pinned, select_template
from agentforge.worker.runner import JobContext, PermanentJobError, register


def _fail_run(ctx: JobContext, run_id: uuid.UUID, code: str, message: str) -> None:
    with ctx.scoped() as ts:
        run = ts.session.execute(select(GenerationRun).where(GenerationRun.id == run_id)).scalar_one()
        run.status, run.error = "failed", {"code": code, "message": message}


@register(JobType.GENERATE_ARTIFACTS)
def run_generation(ctx: JobContext) -> dict[str, Any]:
    run_id, project_id, spec_id = (uuid.UUID(ctx.payload[k]) for k in ("run_id", "project_id", "spec_id"))
    try:
        return _generate(ctx, run_id, project_id, spec_id)
    except PermanentJobError as exc:
        _fail_run(ctx, run_id, exc.code, str(exc))
        raise
    except AgentForgeError as exc:
        _fail_run(ctx, run_id, exc.code, exc.message)
        raise PermanentJobError(exc.message, code=exc.code, details=exc.details) from exc


def _generate(
    ctx: JobContext, run_id: uuid.UUID, project_id: uuid.UUID, spec_id: uuid.UUID
) -> dict[str, Any]:
    with ctx.scoped() as ts:
        run = ts.session.execute(select(GenerationRun).where(GenerationRun.id == run_id)).scalar_one_or_none()
        row = ts.session.execute(select(AgentSpecRow).where(AgentSpecRow.id == spec_id)).scalar_one_or_none()
        project = ts.session.execute(select(Project).where(Project.id == project_id)).scalar_one_or_none()
        if run is None or row is None or project is None:
            raise PermanentJobError("Generation inputs not found.", code="INPUT_NOT_FOUND")
        if row.status != "approved":
            raise PermanentJobError("The spec is no longer approved.", code="SPEC_NOT_APPROVED")
        spec = AgentSpec.model_validate(row.spec_json)
        spec_version = row.version
        api_version = spec.agent.target_api_version
        if int(api_version.split(".")[0]) < MIN_SUPPORTED_API_MAJOR:
            raise PermanentJobError(
                f"API {api_version} has no supported adapter.", code="ADAPTER_UNSUPPORTED"
            )
        tpl_row = select_template(
            ts.session,
            family=project.template_family,
            agent_family=project.agent_family,
            api_version=api_version,
        )
        pinned = load_pinned(tpl_row)
        template_set = {pinned.key: pinned.version}
        verification = tpl_row.verification
        run.status, run.template_set, run.api_version = "running", template_set, api_version
    ctx.event("Generation started", data={"templates": template_set, "verification": verification})

    built = builder.build(spec, pinned, spec_version=spec_version)  # pure; no DB transaction held

    with ctx.scoped() as ts:
        existing = ts.session.execute(
            select(Package).where(Package.project_id == project_id, Package.checksum == built.checksum)
        ).scalar_one_or_none()
        run = ts.session.execute(select(GenerationRun).where(GenerationRun.id == run_id)).scalar_one()
        if existing is not None:  # identical inputs ⇒ identical package: reuse, never duplicate (determinism)
            run.status = "completed"
            if existing.status == "superseded":
                existing.status = "generated"
            package_id, reused = existing.id, True
        else:
            package_id, reused = uuid.uuid4(), False
            store = get_store()
            prefix = store.prefix(ctx.org_id, package_id)
            store.put_package(prefix, built.files)
            ts.session.add(
                Package(
                    id=package_id,
                    organization_id=ctx.org_id,
                    project_id=project_id,
                    generation_run_id=run_id,
                    spec_id=spec_id,
                    checksum=built.checksum,
                    api_version=api_version,
                    template_set=template_set,
                    manifest=built.manifest,
                    file_count=len(built.files),
                    size_bytes=built.size_bytes,
                    storage_prefix=prefix,
                    unverified_templates=verification != "cli_verified",
                    status="generated",
                )
            )
            ts.session.flush()
            for f in built.manifest["files"]:
                ts.session.add(
                    Artifact(
                        organization_id=ctx.org_id,
                        package_id=package_id,
                        generation_run_id=run_id,
                        template_key=pinned.key,
                        template_version=pinned.version,
                        path=f["path"],
                        kind=f["kind"],
                        checksum=f["sha256"],
                        size_bytes=f["size"],
                    )
                )
            run.status = "completed"
        for other in ts.session.execute(
            select(Package).where(Package.project_id == project_id, Package.id != package_id)
        ).scalars():
            if other.status != "superseded":
                other.status = "superseded"  # a new package invalidates earlier ones as deployment candidates
        project = ts.session.execute(select(Project).where(Project.id == project_id)).scalar_one()
        advance_project(project, ProjectStatus.GENERATED)
        audit.record(
            ts.session,
            org_id=ctx.org_id,
            actor_id=ctx.user_id,
            event_type="package.generated",
            target_type="package",
            target_id=package_id,
            payload={
                "checksum": built.checksum,
                "files": len(built.files),
                "reused": reused,
                "templates": template_set,
                "unverified_templates": verification != "cli_verified",
            },
        )
    ctx.event(
        "Package ready", data={"package_id": str(package_id), "checksum": built.checksum, "reused": reused}
    )
    return {"package_id": str(package_id), "checksum": built.checksum, "reused": reused}


_ = Template

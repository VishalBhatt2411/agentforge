from __future__ import annotations

import io
import uuid
import zipfile

from fastapi import APIRouter, Response, status
from sqlalchemy import select

from agentforge.core.deps import IdempotencyKey, TenantCtx
from agentforge.core.errors import Conflict, NotFound, PreconditionFailed
from agentforge.db.models import AgentSpecRow, GenerationRun, Package, Template
from agentforge.domain.checksum import sha256_hex
from agentforge.domain.enums import JobType, SpecStatus
from agentforge.domain.permissions import Permission
from agentforge.integrations.storage.local import StorageError, get_store
from agentforge.modules.audit import service as audit
from agentforge.modules.generation.schemas import (
    FileOut,
    GenerateRequest,
    GenerationRunOut,
    PackageOut,
    TemplateOut,
)
from agentforge.modules.jobs import service as jobs
from agentforge.modules.projects import service as project_service

router = APIRouter(tags=["generation"])


def get_package(ctx: TenantCtx, package_id: uuid.UUID) -> Package:
    row = ctx.session.execute(select(Package).where(Package.id == package_id)).scalar_one_or_none()
    if row is None:
        raise NotFound("Package not found.", code="PACKAGE_NOT_FOUND")
    return row


@router.get("/templates", response_model=list[TemplateOut])
def list_templates(ctx: TenantCtx) -> list[Template]:
    ctx.require(Permission.READ)
    return list(
        ctx.session.execute(
            select(Template).order_by(Template.template_key, Template.version.desc())
        ).scalars()
    )


@router.post(
    "/projects/{project_id}/generate", response_model=GenerationRunOut, status_code=status.HTTP_202_ACCEPTED
)
def generate(
    project_id: uuid.UUID, ctx: TenantCtx, idem: IdempotencyKey, body: GenerateRequest | None = None
) -> GenerationRunOut:
    ctx.require(Permission.GENERATE_RUN)
    project = project_service.get_project(ctx, project_id)
    spec_id = (body.spec_id if body else None) or ctx.session.execute(
        select(AgentSpecRow.id).where(
            AgentSpecRow.project_id == project_id, AgentSpecRow.status == SpecStatus.APPROVED.value
        )
    ).scalar_one_or_none()
    if spec_id is None:
        raise PreconditionFailed(
            "Approve an agent spec before generating artifacts.", code="SPEC_NOT_APPROVED"
        )
    spec = ctx.session.execute(
        select(AgentSpecRow).where(AgentSpecRow.id == spec_id, AgentSpecRow.project_id == project_id)
    ).scalar_one_or_none()
    if spec is None:
        raise NotFound("Agent spec not found.", code="SPEC_NOT_FOUND")
    if spec.status != SpecStatus.APPROVED.value:
        raise PreconditionFailed("Only an approved spec can be generated.", code="SPEC_NOT_APPROVED")
    run = GenerationRun(
        organization_id=ctx.org_id,
        project_id=project.id,
        spec_id=spec.id,
        api_version=project.target_api_version,
        template_set={},
        status="queued",
        created_by=ctx.user.id,
    )
    ctx.session.add(run)
    ctx.session.flush()
    job, created = jobs.enqueue(
        ctx.session,
        org_id=ctx.org_id,
        job_type=JobType.GENERATE_ARTIFACTS,
        created_by=ctx.user.id,
        idempotency_key=idem,
        payload={"run_id": str(run.id), "project_id": str(project.id), "spec_id": str(spec.id)},
    )
    if not created:  # idempotent replay: discard the duplicate run row created above
        ctx.session.delete(run)
        ctx.session.flush()
        existing = ctx.session.execute(
            select(GenerationRun).where(GenerationRun.id == uuid.UUID(job.payload["run_id"]))
        ).scalar_one()
        return GenerationRunOut.model_validate(existing).model_copy(update={"job_id": job.id})
    audit.record_ctx(
        ctx,
        "package.generation_requested",
        "project",
        project.id,
        {"run_id": str(run.id), "spec_id": str(spec.id), "job_id": str(job.id)},
    )
    return GenerationRunOut.model_validate(run).model_copy(update={"job_id": job.id})


@router.get("/projects/{project_id}/generation-runs", response_model=list[GenerationRunOut])
def list_runs(project_id: uuid.UUID, ctx: TenantCtx) -> list[GenerationRun]:
    ctx.require(Permission.READ)
    project_service.get_project(ctx, project_id)
    return list(
        ctx.session.execute(
            select(GenerationRun)
            .where(GenerationRun.project_id == project_id)
            .order_by(GenerationRun.created_at.desc())
        ).scalars()
    )


@router.get("/projects/{project_id}/packages", response_model=list[PackageOut])
def list_packages(project_id: uuid.UUID, ctx: TenantCtx) -> list[Package]:
    ctx.require(Permission.READ)
    project_service.get_project(ctx, project_id)
    return list(
        ctx.session.execute(
            select(Package).where(Package.project_id == project_id).order_by(Package.created_at.desc())
        ).scalars()
    )


@router.get("/packages/{package_id}", response_model=PackageOut)
def package_detail(package_id: uuid.UUID, ctx: TenantCtx) -> Package:
    ctx.require(Permission.READ)
    return get_package(ctx, package_id)


def _verified_bytes(pkg: Package, path: str) -> tuple[bytes, str]:
    entry = next((f for f in pkg.manifest["files"] if f["path"] == path), None)
    if entry is None:
        raise NotFound("File not found in package.", code="FILE_NOT_FOUND")
    try:
        data = get_store().read_file(pkg.storage_prefix, path)
    except StorageError as exc:
        raise NotFound("File not found in storage.", code="FILE_NOT_FOUND") from exc
    if sha256_hex(data) != entry["sha256"]:
        raise Conflict("Stored file does not match the package manifest.", code="PACKAGE_TAMPERED")
    return data, entry["sha256"]


@router.get("/packages/{package_id}/files/{path:path}", response_model=FileOut)
def package_file(package_id: uuid.UUID, path: str, ctx: TenantCtx) -> FileOut:
    ctx.require(Permission.READ)
    pkg = get_package(ctx, package_id)
    data, digest = _verified_bytes(pkg, path)
    return FileOut(path=path, sha256=digest, size=len(data), content=data.decode("utf-8"))


@router.get("/packages/{package_id}/download")
def package_download(package_id: uuid.UUID, ctx: TenantCtx) -> Response:
    ctx.require(Permission.READ)
    pkg = get_package(ctx, package_id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in pkg.manifest["files"]:
            data, _ = _verified_bytes(pkg, f["path"])
            info = zipfile.ZipInfo(f["path"], date_time=(1980, 1, 1, 0, 0, 0))  # deterministic archive
            zf.writestr(info, data)
    audit.record_ctx(ctx, "package.downloaded", "package", pkg.id, {"checksum": pkg.checksum})
    return Response(
        buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="package-{pkg.checksum[:12]}.zip"'},
    )

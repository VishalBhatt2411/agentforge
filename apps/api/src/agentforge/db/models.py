"""Persistence model. Tenant-owned tables carry ``organization_id`` and are protected by FORCE RLS (migration 0002).

Parent/child links between tenant tables use composite ``(organization_id, id)`` foreign keys so a cross-tenant
reference is impossible at the database level (ADR-0006).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NOW = func.now()
UUID_DEFAULT = text("gen_random_uuid()")


class Base(DeclarativeBase):
    pass


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, server_default=UUID_DEFAULT)


def org_fk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)


def ts() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=NOW)


def jsonb(default: str = "'{}'::jsonb") -> Mapped[Any]:
    return mapped_column(JSONB, nullable=False, server_default=text(default))


def tfk(
    *cols: str, parent: str, parent_cols: tuple[str, ...] | None = None, name: str | None = None
) -> ForeignKeyConstraint:
    """Composite tenant-aware FK: (organization_id, <col>) -> parent(organization_id, id)."""
    p_cols = parent_cols or ("id",) * len(cols)
    return ForeignKeyConstraint(
        ["organization_id", *cols],
        [f"{parent}.organization_id", *[f"{parent}.{c}" for c in p_cols]],
        name=name,
    )


def in_check(column: str, values: list[str], name: str) -> CheckConstraint:
    quoted = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({quoted})", name=name)


# ───────────────────────── identity & tenancy ─────────────────────────


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = pk()
    auth_subject: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = ts()
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_users_email", "email"),)


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active")
    production_deployments_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    allow_self_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    validation_freshness_hours: Mapped[int] = mapped_column(Integer, nullable=False, server_default="72")
    created_at: Mapped[datetime] = ts()
    __table_args__ = (
        in_check("status", ["active", "suspended"], "ck_org_status"),
        CheckConstraint("validation_freshness_hours BETWEEN 1 AND 216", name="ck_org_freshness"),
        CheckConstraint("slug ~ '^[a-z0-9][a-z0-9-]{1,98}[a-z0-9]$'", name="ck_org_slug"),
    )


class Membership(Base):
    __tablename__ = "memberships"
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active")
    created_at: Mapped[datetime] = ts()
    __table_args__ = (
        in_check("role", ["OWNER", "ADMIN", "ARCHITECT", "DEVELOPER", "QA", "VIEWER"], "ck_membership_role"),
        in_check("status", ["active", "suspended"], "ck_membership_status"),
        Index("ix_memberships_user", "user_id"),
    )


class Invitation(Base):
    __tablename__ = "invitations"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    invited_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = ts()
    __table_args__ = (
        in_check("role", ["OWNER", "ADMIN", "ARCHITECT", "DEVELOPER", "QA", "VIEWER"], "ck_invitation_role"),
        in_check("status", ["pending", "accepted", "revoked", "expired"], "ck_invitation_status"),
        Index(
            "uq_invitation_pending",
            "organization_id",
            "email",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_invitations_email", "email"),
    )


# ───────────────────────── clients & salesforce ─────────────────────────


class Client(Base):
    __tablename__ = "clients"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = ts()
    updated_at: Mapped[datetime] = ts()
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_clients_org_name"),
        UniqueConstraint("organization_id", "id", name="uq_clients_org_id"),
    )


class SfConnection(Base):
    __tablename__ = "sf_connections"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    declared_org_type: Mapped[str] = mapped_column(String(30), nullable=False)
    org_type: Mapped[str] = mapped_column(String(30), nullable=False)  # derived from the org (ADR-0002)
    sf_org_id: Mapped[str] = mapped_column(String(18), nullable=False)
    org_name: Mapped[str | None] = mapped_column(String(255))
    instance_url: Mapped[str] = mapped_column(Text, nullable=False)
    username: Mapped[str | None] = mapped_column(String(255))
    api_version: Mapped[str | None] = mapped_column(String(20))
    organization_type_raw: Mapped[str | None] = mapped_column(String(80))
    scopes: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, server_default=text("'{}'"))
    token_envelope: Mapped[bytes | None] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="connected")
    deploy_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    readiness: Mapped[dict[str, Any]] = jsonb()
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = ts()
    updated_at: Mapped[datetime] = ts()
    __table_args__ = (
        tfk("client_id", parent="clients"),
        UniqueConstraint("organization_id", "id", name="uq_sfconn_org_id"),
        in_check("org_type", ["sandbox", "developer_edition", "production"], "ck_sfconn_org_type"),
        in_check("declared_org_type", ["sandbox", "developer_edition", "production"], "ck_sfconn_declared"),
        in_check("status", ["connected", "expired", "revoked", "error", "disconnected"], "ck_sfconn_status"),
        CheckConstraint("sf_org_id ~ '^00D[A-Za-z0-9]{12}([A-Za-z0-9]{3})?$'", name="ck_sfconn_orgid"),
        Index(
            "uq_sfconn_active_org",
            "organization_id",
            "client_id",
            "sf_org_id",
            unique=True,
            postgresql_where=text("status <> 'disconnected'"),
        ),
        Index("ix_sfconn_client", "organization_id", "client_id"),
    )


class OAuthState(Base):
    __tablename__ = "oauth_states"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    state_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    verifier_envelope: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    declared_org_type: Mapped[str] = mapped_column(String(30), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    redirect_uri: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = ts()
    __table_args__ = (tfk("client_id", parent="clients"),)


class OrgInventorySnapshot(Base):
    __tablename__ = "org_inventory_snapshots"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    connection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    sf_org_id: Mapped[str] = mapped_column(String(18), nullable=False)
    api_version: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="running")
    objects: Mapped[Any] = jsonb("'[]'::jsonb")
    flows: Mapped[Any] = jsonb("'[]'::jsonb")
    apex_actions: Mapped[Any] = jsonb("'[]'::jsonb")
    permission_sets: Mapped[Any] = jsonb("'[]'::jsonb")
    agentforce: Mapped[Any] = jsonb()
    warnings: Mapped[Any] = jsonb("'[]'::jsonb")
    started_at: Mapped[datetime] = ts()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        tfk("connection_id", parent="sf_connections"),
        UniqueConstraint("organization_id", "id", name="uq_snapshot_org_id"),
        in_check("status", ["running", "complete", "partial", "failed"], "ck_snapshot_status"),
        Index("ix_snapshot_conn", "organization_id", "connection_id", "started_at"),
    )


# ───────────────────────── projects, requirements, design ─────────────────────────


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    connection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    agent_family: Mapped[str] = mapped_column(String(50), nullable=False, server_default="internal")
    template_family: Mapped[str] = mapped_column(
        String(80), nullable=False, server_default="sales_productivity"
    )
    target_api_version: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="draft")
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1"
    )  # optimistic concurrency
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = ts()
    updated_at: Mapped[datetime] = ts()
    __table_args__ = (
        tfk("client_id", parent="clients"),
        tfk("connection_id", parent="sf_connections"),
        UniqueConstraint("organization_id", "id", name="uq_projects_org_id"),
        in_check(
            "status",
            [
                "draft",
                "in_design",
                "design_approved",
                "generated",
                "validated",
                "tested",
                "pending_approval",
                "deployed",
                "failed",
            ],
            "ck_project_status",
        ),
        Index("ix_projects_org_status", "organization_id", "status"),
    )


class Requirement(Base):
    __tablename__ = "requirements"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False, server_default="text")
    filename: Mapped[str | None] = mapped_column(String(255))
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="draft")
    analysis: Mapped[Any | None] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = ts()
    __table_args__ = (
        tfk("project_id", parent="projects"),
        UniqueConstraint("organization_id", "id", name="uq_req_org_id"),
        UniqueConstraint("project_id", "version", name="uq_req_project_version"),
        in_check("status", ["draft", "analyzed"], "ck_req_status"),
        in_check("source", ["text", "upload"], "ck_req_source"),
        CheckConstraint("length(content) <= 200000", name="ck_req_size"),
    )


class AgentSpecRow(Base):
    __tablename__ = "agent_specs"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(20), nullable=False)
    spec_json: Mapped[Any] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="draft")
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = ts()
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    __table_args__ = (
        tfk("project_id", parent="projects"),
        tfk("requirement_id", parent="requirements"),
        tfk("snapshot_id", parent="org_inventory_snapshots"),
        UniqueConstraint("organization_id", "id", name="uq_spec_org_id"),
        UniqueConstraint("project_id", "version", name="uq_spec_project_version"),
        in_check("status", ["draft", "in_review", "approved", "superseded"], "ck_spec_status"),
    )


class AiCall(Base):
    __tablename__ = "ai_calls"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    stage: Mapped[str] = mapped_column(String(40), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    prompt_id: Mapped[str] = mapped_column(String(80), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False)
    input_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    output_sha256: Mapped[str | None] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    usage: Mapped[dict[str, Any]] = jsonb()
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = ts()


# ───────────────────────── templates & generation ─────────────────────────


class Template(Base):
    """Global registry (not tenant-owned). Written only by the template sync (owner role)."""

    __tablename__ = "templates"
    id: Mapped[uuid.UUID] = pk()
    template_key: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[str] = mapped_column(String(30), nullable=False)
    family: Mapped[str] = mapped_column(String(80), nullable=False)
    agent_family: Mapped[str] = mapped_column(String(50), nullable=False)
    api_min: Mapped[str] = mapped_column(String(20), nullable=False)
    api_max: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active")
    verification: Mapped[str] = mapped_column(String(20), nullable=False, server_default="unverified")
    verified_with: Mapped[dict[str, Any]] = jsonb()
    manifest: Mapped[Any] = mapped_column(JSONB, nullable=False)
    input_schema: Mapped[Any] = mapped_column(JSONB, nullable=False)
    source_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = ts()
    __table_args__ = (
        UniqueConstraint("template_key", "version", name="uq_template_key_version"),
        in_check("status", ["active", "deprecated", "disabled"], "ck_template_status"),
        in_check("verification", ["unverified", "cli_verified"], "ck_template_verification"),
    )


class GenerationRun(Base):
    __tablename__ = "generation_runs"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    spec_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    api_version: Mapped[str] = mapped_column(String(20), nullable=False)
    template_set: Mapped[Any] = jsonb()
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="queued")
    error: Mapped[Any | None] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = ts()
    __table_args__ = (
        tfk("project_id", parent="projects"),
        tfk("spec_id", parent="agent_specs"),
        UniqueConstraint("organization_id", "id", name="uq_genrun_org_id"),
        in_check("status", ["queued", "running", "completed", "failed"], "ck_genrun_status"),
    )


class Package(Base):
    """Immutable, content-addressed generated source package (the thing approvals bind to)."""

    __tablename__ = "packages"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    generation_run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    spec_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    api_version: Mapped[str] = mapped_column(String(20), nullable=False)
    template_set: Mapped[Any] = mapped_column(JSONB, nullable=False)
    manifest: Mapped[Any] = mapped_column(JSONB, nullable=False)
    file_count: Mapped[int] = mapped_column(Integer, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_prefix: Mapped[str] = mapped_column(Text, nullable=False)
    unverified_templates: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="generated")
    created_at: Mapped[datetime] = ts()
    __table_args__ = (
        tfk("project_id", parent="projects"),
        tfk("generation_run_id", parent="generation_runs"),
        tfk("spec_id", parent="agent_specs"),
        UniqueConstraint("organization_id", "id", name="uq_pkg_org_id"),
        UniqueConstraint("organization_id", "project_id", "checksum", name="uq_pkg_project_checksum"),
        in_check("status", ["generated", "valid", "invalid", "superseded"], "ck_pkg_status"),
        CheckConstraint("checksum ~ '^[0-9a-f]{64}$'", name="ck_pkg_checksum"),
    )


class Artifact(Base):
    __tablename__ = "artifacts"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    package_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    generation_run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    template_key: Mapped[str] = mapped_column(String(100), nullable=False)
    template_version: Mapped[str] = mapped_column(String(30), nullable=False)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="generated")
    created_at: Mapped[datetime] = ts()
    __table_args__ = (
        tfk("package_id", parent="packages"),
        tfk("generation_run_id", parent="generation_runs"),
        UniqueConstraint("package_id", "path", name="uq_artifact_pkg_path"),
        in_check("status", ["generated", "valid", "invalid", "superseded"], "ck_artifact_status"),
    )


# ───────────────────────── validation & testing ─────────────────────────


class ValidationRun(Base):
    __tablename__ = "validation_runs"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    package_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    package_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    connection_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    sf_org_id: Mapped[str | None] = mapped_column(String(18))
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="queued")
    results: Mapped[Any] = jsonb()
    sf_job_id: Mapped[str | None] = mapped_column(String(40))
    validator_version: Mapped[str] = mapped_column(String(40), nullable=False, server_default="1")
    log_key: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = ts()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        tfk("project_id", parent="projects"),
        tfk("package_id", parent="packages"),
        tfk("connection_id", parent="sf_connections"),
        UniqueConstraint("organization_id", "id", name="uq_valrun_org_id"),
        in_check("kind", ["static", "cli_agent_validate", "cli_deploy_validate"], "ck_valrun_kind"),
        in_check("status", ["queued", "running", "passed", "failed", "error"], "ck_valrun_status"),
        Index("ix_valrun_pkg", "organization_id", "package_id", "kind"),
    )


class TestCase(Base):
    __test__ = False
    __tablename__ = "test_cases"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    spec_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    test_name: Mapped[str] = mapped_column(String(200), nullable=False)
    test_type: Mapped[str] = mapped_column(String(30), nullable=False)
    definition: Mapped[Any] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = ts()
    __table_args__ = (
        tfk("project_id", parent="projects"),
        tfk("spec_id", parent="agent_specs"),
        UniqueConstraint("spec_id", "version", "test_name", name="uq_testcase_name"),
        in_check(
            "test_type",
            [
                "positive",
                "negative",
                "boundary",
                "security",
                "permission",
                "hallucination",
                "multi_turn",
                "failure",
            ],
            "ck_testcase_type",
        ),
    )


class TestRun(Base):
    __test__ = False
    __tablename__ = "test_runs"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    package_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    package_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    connection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    org_type: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="queued")
    results: Mapped[Any] = jsonb()
    sf_run_id: Mapped[str | None] = mapped_column(String(40))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = ts()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        tfk("project_id", parent="projects"),
        tfk("package_id", parent="packages"),
        tfk("connection_id", parent="sf_connections"),
        UniqueConstraint("organization_id", "id", name="uq_testrun_org_id"),
        in_check("status", ["queued", "running", "passed", "failed", "error"], "ck_testrun_status"),
        # tests can mutate data: never recorded against production (Doc 1 §14.3)
        CheckConstraint("org_type <> 'production'", name="ck_testrun_not_production"),
    )


# ───────────────────────── deployments & approvals ─────────────────────────


class Deployment(Base):
    __tablename__ = "deployments"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    package_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    package_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    connection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    sf_org_id: Mapped[str] = mapped_column(String(18), nullable=False)
    org_type: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="draft")
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    validation_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    test_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    failure_code: Mapped[str | None] = mapped_column(String(80))
    failure_detail: Mapped[Any | None] = mapped_column(JSONB)
    notes: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = ts()
    updated_at: Mapped[datetime] = ts()
    __table_args__ = (
        tfk("project_id", parent="projects"),
        tfk("package_id", parent="packages"),
        tfk("connection_id", parent="sf_connections"),
        tfk("validation_run_id", parent="validation_runs"),
        tfk("test_run_id", parent="test_runs"),
        UniqueConstraint("organization_id", "id", name="uq_deploy_org_id"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_deploy_idem"),
        in_check(
            "status",
            ["draft", "pending_approval", "approved", "rejected", "deploying", "succeeded", "failed"],
            "ck_deploy_status",
        ),
        in_check("org_type", ["sandbox", "developer_edition", "production"], "ck_deploy_org_type"),
        CheckConstraint("package_checksum ~ '^[0-9a-f]{64}$'", name="ck_deploy_checksum"),
        Index("ix_deploy_org_status", "organization_id", "status"),
        Index("ix_deploy_project", "organization_id", "project_id"),
    )


class Approval(Base):
    """Immutable decision. Stores the complete binding tuple (ADR-0008). UPDATE/DELETE blocked by trigger."""

    __tablename__ = "approvals"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    deployment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    approver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    approver_role: Mapped[str] = mapped_column(String(30), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    package_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    package_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    connection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    sf_org_id: Mapped[str] = mapped_column(String(18), nullable=False)
    validation_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    comments: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = ts()
    __table_args__ = (
        tfk("deployment_id", parent="deployments"),
        UniqueConstraint("organization_id", "id", name="uq_approval_org_id"),
        UniqueConstraint("deployment_id", name="uq_approval_one_per_deployment"),
        in_check("decision", ["approved", "rejected"], "ck_approval_decision"),
    )


class ApprovalRevocation(Base):
    __tablename__ = "approval_revocations"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    approval_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    revoked_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = ts()
    __table_args__ = (
        tfk("approval_id", parent="approvals"),
        UniqueConstraint("approval_id", name="uq_revocation_once"),
    )


class DeploymentAttempt(Base):
    __tablename__ = "deployment_attempts"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    deployment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="running")
    preflight: Mapped[Any] = jsonb()
    mode: Mapped[str | None] = mapped_column(String(20))  # direct | quick
    sf_deploy_job_id: Mapped[str | None] = mapped_column(String(40))
    cli_version: Mapped[str | None] = mapped_column(String(40))
    result: Mapped[Any] = jsonb()
    log_key: Mapped[str | None] = mapped_column(Text)
    error: Mapped[Any | None] = mapped_column(JSONB)
    started_at: Mapped[datetime] = ts()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        tfk("deployment_id", parent="deployments"),
        UniqueConstraint("organization_id", "id", name="uq_attempt_org_id"),
        in_check("status", ["running", "succeeded", "failed", "blocked"], "ck_attempt_status"),
        Index(
            "uq_attempt_one_running",
            "deployment_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
    )


class DeploymentComponent(Base):
    __tablename__ = "deployment_components"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    attempt_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    component_type: Mapped[str] = mapped_column(String(80), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    problem: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = ts()
    __table_args__ = (tfk("attempt_id", parent="deployment_attempts"),)


# ───────────────────────── jobs & audit ─────────────────────────


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    job_type: Mapped[str] = mapped_column(String(60), nullable=False)
    queue: Mapped[str] = mapped_column(String(40), nullable=False, server_default="default")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="queued")
    payload: Mapped[Any] = jsonb()
    result: Mapped[Any | None] = mapped_column(JSONB)
    error: Mapped[Any | None] = mapped_column(JSONB)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="3")
    safe_to_requeue: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    run_after: Mapped[datetime] = ts()
    locked_by: Mapped[str | None] = mapped_column(String(80))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = ts()
    updated_at: Mapped[datetime] = ts()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_jobs_org_id"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_jobs_idem"),
        in_check("status", ["queued", "running", "completed", "failed", "cancelled"], "ck_job_status"),
        Index("ix_jobs_claim", "status", "run_after", postgresql_where=text("status = 'queued'")),
    )


class JobEvent(Base):
    __tablename__ = "job_events"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    level: Mapped[str] = mapped_column(String(10), nullable=False, server_default="info")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[dict[str, Any]] = jsonb()
    created_at: Mapped[datetime] = ts()
    __table_args__ = (tfk("job_id", parent="jobs"), Index("ix_job_events_job", "job_id", "created_at"))


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[uuid.UUID] = pk()
    organization_id: Mapped[uuid.UUID] = org_fk()
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(60))
    target_id: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = jsonb()
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = ts()
    __table_args__ = (Index("ix_audit_org_created", "organization_id", "created_at"),)


# Tenant-owned tables that receive standard RLS (organization_id = app.current_org). `organizations` and
# `memberships`/`users` have bespoke policies (see migration 0002).
TENANT_TABLES: list[str] = [
    "invitations",
    "clients",
    "sf_connections",
    "oauth_states",
    "org_inventory_snapshots",
    "projects",
    "requirements",
    "agent_specs",
    "ai_calls",
    "generation_runs",
    "packages",
    "artifacts",
    "validation_runs",
    "test_cases",
    "test_runs",
    "deployments",
    "approvals",
    "approval_revocations",
    "deployment_attempts",
    "deployment_components",
    "job_events",
    "audit_events",
]

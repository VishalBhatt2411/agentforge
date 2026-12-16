"""Canonical enumerations. Values are persisted as VARCHAR and validated in API schemas (Doc 2 §8.3)."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    """The six roles of Doc 2 (owner override #2)."""

    OWNER = "OWNER"
    ADMIN = "ADMIN"
    ARCHITECT = "ARCHITECT"
    DEVELOPER = "DEVELOPER"
    QA = "QA"
    VIEWER = "VIEWER"


class MembershipStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class OrgType(StrEnum):
    """Salesforce environment classes (owner override #1). Always derived from the org, never from the client."""

    SANDBOX = "sandbox"
    DEVELOPER_EDITION = "developer_edition"
    PRODUCTION = "production"


class ConnectionStatus(StrEnum):
    CONNECTED = "connected"
    EXPIRED = "expired"
    REVOKED = "revoked"
    ERROR = "error"
    DISCONNECTED = "disconnected"


class ProjectStatus(StrEnum):
    DRAFT = "draft"
    IN_DESIGN = "in_design"
    DESIGN_APPROVED = "design_approved"
    GENERATED = "generated"
    VALIDATED = "validated"
    TESTED = "tested"
    PENDING_APPROVAL = "pending_approval"
    DEPLOYED = "deployed"
    FAILED = "failed"


class RequirementStatus(StrEnum):
    DRAFT = "draft"
    ANALYZED = "analyzed"


class SpecStatus(StrEnum):
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    SUPERSEDED = "superseded"


class PackageStatus(StrEnum):
    GENERATED = "generated"
    VALID = "valid"
    INVALID = "invalid"
    SUPERSEDED = "superseded"


class RunStatus(StrEnum):
    """validation_runs / test_runs."""

    QUEUED = "queued"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"


class DeploymentStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    DEPLOYING = "deploying"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ApprovalDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


class AttemptStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"  # pre-flight refused to execute


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobType(StrEnum):
    DISCOVERY = "salesforce.discovery"
    ANALYZE_REQUIREMENT = "design.analyze_requirement"
    GENERATE_SPEC = "design.generate_spec"
    GENERATE_ARTIFACTS = "generation.generate_artifacts"
    VALIDATE_STATIC = "validation.static"
    VALIDATE_CLI = "validation.cli"
    GENERATE_TESTS = "testing.generate_tests"
    RUN_TESTS = "testing.run_tests"
    DEPLOY_VALIDATE = "deployment.validate"
    DEPLOY_EXECUTE = "deployment.execute"
    DEPLOY_RECONCILE = "deployment.reconcile"


class TemplateStatus(StrEnum):
    ACTIVE = "active"
    DEPRECATED = "deprecated"
    DISABLED = "disabled"


class TemplateVerification(StrEnum):
    UNVERIFIED = "unverified"
    CLI_VERIFIED = "cli_verified"


class TestType(StrEnum):
    __test__ = False  # not a pytest class

    POSITIVE = "positive"
    NEGATIVE = "negative"
    BOUNDARY = "boundary"
    SECURITY = "security"
    PERMISSION = "permission"
    HALLUCINATION = "hallucination"
    MULTI_TURN = "multi_turn"
    FAILURE = "failure"

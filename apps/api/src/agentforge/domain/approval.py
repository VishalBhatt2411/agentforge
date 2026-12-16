"""Approval binding (ADR-0008, Doc 1 §7.2 / §13.1 — strict).

An approval is valid for exactly one deployment id, one target org id and one package checksum. The worker
re-verifies *everything* immediately before execution via :func:`evaluate_preflight`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from agentforge.domain.enums import ApprovalDecision, ConnectionStatus, DeploymentStatus, OrgType, Role
from agentforge.domain.environment import (
    TenantPolicy,
    TestEvidence,
    ValidationEvidence,
    Violation,
    is_production,
    production_violations,
)
from agentforge.domain.permissions import Permission, has_permission

ALLOWED_OAUTH_SCOPES = frozenset({"api", "refresh_token", "offline_access", "id", "openid"})


@dataclass(frozen=True)
class ApprovalBinding:
    """What the approver actually approved. Persisted immutably on the approval row."""

    deployment_id: UUID
    sf_org_id: str
    connection_id: UUID
    package_id: UUID
    package_checksum: str
    approver_id: UUID
    approver_role: Role
    validation_run_id: UUID | None = None


def approval_request_violations(
    *,
    approver_id: UUID,
    approver_role: Role,
    requester_id: UUID,
    org_type: OrgType,
    policy: TenantPolicy,
    deployment_status: DeploymentStatus,
) -> list[Violation]:
    """Checks applied when someone clicks Approve/Reject."""
    found: list[Violation] = []
    if deployment_status is not DeploymentStatus.PENDING_APPROVAL:
        found.append(Violation("DEPLOYMENT_NOT_PENDING", "Only deployments pending approval can be decided."))
    if not has_permission(approver_role, Permission.DEPLOYMENTS_APPROVE):
        found.append(
            Violation("APPROVER_NOT_AUTHORIZED", "The approver lacks the deployments.approve permission.")
        )
    if approver_id == requester_id and not self_approval_allowed(org_type, policy):
        found.append(
            Violation("SELF_APPROVAL_FORBIDDEN", "The requester cannot approve their own deployment.")
        )
    return found


def self_approval_allowed(org_type: OrgType, policy: TenantPolicy) -> bool:
    """Never for production; otherwise only when the tenant explicitly allows it."""
    return (not is_production(org_type)) and policy.allow_self_approval


@dataclass(frozen=True)
class ApprovalRecord:
    approval_id: UUID
    deployment_id: UUID
    decision: ApprovalDecision
    binding: ApprovalBinding
    revoked: bool


@dataclass(frozen=True)
class PreflightFacts:
    """Everything the worker observed at execution time (fresh reads — nothing cached from request time)."""

    deployment_id: UUID
    deployment_status: DeploymentStatus
    deployment_checksum: str
    deployment_connection_id: UUID
    deployment_sf_org_id: str
    deployment_org_type: OrgType
    requester_id: UUID
    approval: ApprovalRecord | None
    recomputed_package_checksum: str | None  # None = package unreadable / missing
    connection_status: ConnectionStatus
    connection_sf_org_id: str
    connection_org_type: OrgType
    live_sf_org_id: str | None  # result of a live identity call; None = could not verify
    live_org_type: OrgType | None
    granted_scopes: frozenset[str]
    approver_role_now: Role | None  # None = no longer an active member
    requester_role_now: Role | None
    policy: TenantPolicy
    connection_deploy_enabled: bool
    active_attempt_exists: bool
    template_set_deployable: bool  # False if any template is unverified (ADR-0010)
    validation: ValidationEvidence | None = None
    tests: TestEvidence | None = None
    now: datetime | None = None
    extra: dict[str, str] = field(default_factory=dict)


# Violations that mean *what was approved is no longer what would run*: the approval is dead and a new deployment +
# approval is required. Anything else (connection offline, stale validation, policy toggled off…) is recoverable:
# execution is blocked now, but the approval stays valid and the user may retry once the condition is fixed.
INVALIDATING_CODES = frozenset(
    {
        "APPROVAL_MISSING",
        "APPROVAL_NOT_APPROVED",
        "APPROVAL_REVOKED",
        "APPROVAL_DEPLOYMENT_MISMATCH",
        "CHECKSUM_CHANGED_AFTER_APPROVAL",
        "TARGET_CHANGED_AFTER_APPROVAL",
        "SELF_APPROVAL_FORBIDDEN",
        "APPROVER_NO_LONGER_AUTHORIZED",
        "REQUESTER_NO_LONGER_AUTHORIZED",
        "PACKAGE_TAMPERED",
        "CONNECTION_ORG_CHANGED",
        "LIVE_ORG_MISMATCH",
        "ORG_TYPE_CHANGED",
        "CONNECTION_ORG_TYPE_CHANGED",
        "PRODUCTION_VALIDATION_CHECKSUM_MISMATCH",
        "PRODUCTION_VALIDATION_ORG_MISMATCH",
    }
)


def invalidates_approval(violations: list[Violation]) -> bool:
    return any(v.code in INVALIDATING_CODES for v in violations)


def evaluate_preflight(facts: PreflightFacts) -> list[Violation]:
    """Return every reason execution must NOT proceed. Empty list ⇒ safe to execute."""
    v: list[Violation] = []
    appr = facts.approval

    if facts.deployment_status is not DeploymentStatus.APPROVED:
        v.append(
            Violation(
                "DEPLOYMENT_NOT_APPROVED",
                f"Deployment status is {facts.deployment_status}, expected approved.",
            )
        )

    if appr is None:
        v.append(Violation("APPROVAL_MISSING", "No approval exists for this deployment."))
    else:
        b = appr.binding
        if appr.decision is not ApprovalDecision.APPROVED:
            v.append(Violation("APPROVAL_NOT_APPROVED", "The recorded decision is not an approval."))
        if appr.revoked:
            v.append(Violation("APPROVAL_REVOKED", "The approval was revoked."))
        if b.deployment_id != facts.deployment_id or appr.deployment_id != facts.deployment_id:
            v.append(
                Violation("APPROVAL_DEPLOYMENT_MISMATCH", "The approval belongs to a different deployment.")
            )
        if b.package_checksum != facts.deployment_checksum:
            v.append(
                Violation(
                    "CHECKSUM_CHANGED_AFTER_APPROVAL",
                    "The deployment checksum differs from the approved checksum.",
                )
            )
        if b.sf_org_id != facts.deployment_sf_org_id or b.connection_id != facts.deployment_connection_id:
            v.append(
                Violation(
                    "TARGET_CHANGED_AFTER_APPROVAL", "The deployment target differs from the approved target."
                )
            )
        if b.approver_id == facts.requester_id and not self_approval_allowed(
            facts.deployment_org_type, facts.policy
        ):
            v.append(
                Violation("SELF_APPROVAL_FORBIDDEN", "Self-approval is not permitted for this deployment.")
            )
        if facts.approver_role_now is None or not has_permission(
            facts.approver_role_now, Permission.DEPLOYMENTS_APPROVE
        ):
            v.append(
                Violation(
                    "APPROVER_NO_LONGER_AUTHORIZED",
                    "The approver is no longer authorized to approve deployments.",
                )
            )

    if facts.recomputed_package_checksum is None:
        v.append(Violation("PACKAGE_UNREADABLE", "The package could not be read from storage."))
    elif facts.recomputed_package_checksum != facts.deployment_checksum:
        v.append(Violation("PACKAGE_TAMPERED", "The stored package no longer matches the approved checksum."))

    if facts.connection_status is not ConnectionStatus.CONNECTED:
        v.append(Violation("CONNECTION_NOT_CONNECTED", f"Connection status is {facts.connection_status}."))
    if facts.connection_sf_org_id != facts.deployment_sf_org_id:
        v.append(Violation("CONNECTION_ORG_CHANGED", "The connection no longer points at the approved org."))
    if facts.live_sf_org_id is None:
        v.append(Violation("LIVE_IDENTITY_UNVERIFIED", "The org identity could not be verified live."))
    elif facts.live_sf_org_id != facts.deployment_sf_org_id:
        v.append(Violation("LIVE_ORG_MISMATCH", "The live org id does not match the approved org id."))
    if facts.live_org_type is not None and facts.live_org_type is not facts.deployment_org_type:
        v.append(Violation("ORG_TYPE_CHANGED", "The org environment type changed since approval."))
    if facts.connection_org_type is not facts.deployment_org_type:
        v.append(
            Violation(
                "CONNECTION_ORG_TYPE_CHANGED", "The connection environment type changed since approval."
            )
        )

    if not facts.granted_scopes <= ALLOWED_OAUTH_SCOPES:
        extra = ", ".join(sorted(facts.granted_scopes - ALLOWED_OAUTH_SCOPES))
        v.append(
            Violation("SCOPES_EXCESSIVE", f"Connection holds scopes beyond the least-privilege set: {extra}.")
        )

    if facts.requester_role_now is None or not has_permission(
        facts.requester_role_now, Permission.DEPLOYMENTS_REQUEST
    ):
        v.append(
            Violation(
                "REQUESTER_NO_LONGER_AUTHORIZED",
                "The requester is no longer authorized to request deployments.",
            )
        )
    if facts.active_attempt_exists:
        v.append(
            Violation(
                "ATTEMPT_ALREADY_ACTIVE", "An execution attempt is already in progress for this deployment."
            )
        )
    if not facts.template_set_deployable:
        v.append(
            Violation(
                "TEMPLATES_UNVERIFIED",
                "The package uses templates not yet verified by the Salesforce CLI (ADR-0010).",
            )
        )

    if is_production(facts.deployment_org_type):
        v.extend(
            production_violations(
                policy=facts.policy,
                connection_deploy_enabled=facts.connection_deploy_enabled,
                package_checksum=facts.deployment_checksum,
                sf_org_id=facts.deployment_sf_org_id,
                validation=facts.validation,
                tests=facts.tests,
                now=facts.now,
            )
        )
    return v

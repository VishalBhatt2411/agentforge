"""The approval-binding test matrix (ADR-0008 / Doc 1 §7.2, §13.1): every way an approval can go stale or wrong."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from agentforge.domain.approval import (
    ApprovalBinding,
    ApprovalRecord,
    PreflightFacts,
    approval_request_violations,
    evaluate_preflight,
)
from agentforge.domain.enums import ApprovalDecision, ConnectionStatus, DeploymentStatus, OrgType, Role
from agentforge.domain.environment import TenantPolicy, TestEvidence, ValidationEvidence

CHECKSUM = "a" * 64
ORG = "00D000000000001AAA"
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)


def _facts(org_type: OrgType = OrgType.SANDBOX, **over) -> PreflightFacts:
    dep, conn, pkg, requester, approver = (uuid.uuid4() for _ in range(5))
    binding = ApprovalBinding(dep, ORG, conn, pkg, CHECKSUM, approver, Role.ADMIN)
    base = PreflightFacts(
        deployment_id=dep,
        deployment_status=DeploymentStatus.APPROVED,
        deployment_checksum=CHECKSUM,
        deployment_connection_id=conn,
        deployment_sf_org_id=ORG,
        deployment_org_type=org_type,
        requester_id=requester,
        approval=ApprovalRecord(uuid.uuid4(), dep, ApprovalDecision.APPROVED, binding, revoked=False),
        recomputed_package_checksum=CHECKSUM,
        connection_status=ConnectionStatus.CONNECTED,
        connection_sf_org_id=ORG,
        connection_org_type=org_type,
        live_sf_org_id=ORG,
        live_org_type=org_type,
        granted_scopes=frozenset({"api", "refresh_token"}),
        approver_role_now=Role.ADMIN,
        requester_role_now=Role.DEVELOPER,
        policy=TenantPolicy(production_deployments_enabled=True),
        connection_deploy_enabled=True,
        active_attempt_exists=False,
        template_set_deployable=True,
        now=NOW,
    )
    if org_type is OrgType.PRODUCTION:
        base = replace(
            base,
            validation=ValidationEvidence(True, CHECKSUM, ORG, "0Af000000000001", NOW - timedelta(hours=2)),
            tests=TestEvidence(True, CHECKSUM, OrgType.SANDBOX),
        )
    return replace(base, **over)


def codes(facts: PreflightFacts) -> set[str]:
    return {v.code for v in evaluate_preflight(facts)}


@pytest.mark.parametrize("org_type", list(OrgType))
def test_clean_facts_pass(org_type: OrgType) -> None:
    assert evaluate_preflight(_facts(org_type)) == []


def test_missing_approval() -> None:
    assert "APPROVAL_MISSING" in codes(_facts(approval=None))


def test_rejected_decision_is_not_an_approval() -> None:
    f = _facts()
    assert "APPROVAL_NOT_APPROVED" in codes(
        replace(f, approval=replace(f.approval, decision=ApprovalDecision.REJECTED))
    )


def test_revoked_approval() -> None:
    f = _facts()
    assert "APPROVAL_REVOKED" in codes(replace(f, approval=replace(f.approval, revoked=True)))


def test_approval_for_another_deployment() -> None:
    f = _facts()
    other = replace(f.approval.binding, deployment_id=uuid.uuid4())
    assert "APPROVAL_DEPLOYMENT_MISMATCH" in codes(replace(f, approval=replace(f.approval, binding=other)))


def test_checksum_changed_after_approval() -> None:
    f = _facts()
    assert "CHECKSUM_CHANGED_AFTER_APPROVAL" in codes(
        replace(f, deployment_checksum="b" * 64, recomputed_package_checksum="b" * 64)
    )


def test_stored_package_tampered() -> None:
    assert "PACKAGE_TAMPERED" in codes(_facts(recomputed_package_checksum="c" * 64))


def test_package_missing_from_storage() -> None:
    assert "PACKAGE_UNREADABLE" in codes(_facts(recomputed_package_checksum=None))


def test_target_org_changed_after_approval() -> None:
    f = _facts()
    assert "TARGET_CHANGED_AFTER_APPROVAL" in codes(replace(f, deployment_sf_org_id="00D000000000009AAA"))
    assert "TARGET_CHANGED_AFTER_APPROVAL" in codes(replace(f, deployment_connection_id=uuid.uuid4()))


@pytest.mark.parametrize(
    "status",
    [
        ConnectionStatus.EXPIRED,
        ConnectionStatus.REVOKED,
        ConnectionStatus.ERROR,
        ConnectionStatus.DISCONNECTED,
    ],
)
def test_connection_must_still_be_connected(status: ConnectionStatus) -> None:
    assert "CONNECTION_NOT_CONNECTED" in codes(_facts(connection_status=status))


def test_connection_repointed_to_other_org() -> None:
    assert "CONNECTION_ORG_CHANGED" in codes(_facts(connection_sf_org_id="00D000000000009AAA"))


def test_live_identity_must_match() -> None:
    assert "LIVE_ORG_MISMATCH" in codes(_facts(live_sf_org_id="00D000000000009AAA"))
    assert "LIVE_IDENTITY_UNVERIFIED" in codes(_facts(live_sf_org_id=None))


def test_org_type_change_blocks() -> None:
    assert "ORG_TYPE_CHANGED" in codes(_facts(live_org_type=OrgType.PRODUCTION))


def test_approver_lost_authorization() -> None:
    assert "APPROVER_NO_LONGER_AUTHORIZED" in codes(_facts(approver_role_now=Role.DEVELOPER))
    assert "APPROVER_NO_LONGER_AUTHORIZED" in codes(_facts(approver_role_now=None))


def test_requester_lost_authorization() -> None:
    assert "REQUESTER_NO_LONGER_AUTHORIZED" in codes(_facts(requester_role_now=Role.VIEWER))


def test_excess_scopes_block() -> None:
    assert "SCOPES_EXCESSIVE" in codes(_facts(granted_scopes=frozenset({"api", "full"})))


def test_active_attempt_blocks_duplicate_execution() -> None:
    assert "ATTEMPT_ALREADY_ACTIVE" in codes(_facts(active_attempt_exists=True))


def test_unverified_templates_block() -> None:
    assert "TEMPLATES_UNVERIFIED" in codes(_facts(template_set_deployable=False))


def test_wrong_deployment_status_blocks() -> None:
    assert "DEPLOYMENT_NOT_APPROVED" in codes(_facts(deployment_status=DeploymentStatus.PENDING_APPROVAL))


# ── self approval ──
def test_self_approval_denied_by_default() -> None:
    f = _facts()
    same = replace(f.approval.binding, approver_id=f.requester_id)
    assert "SELF_APPROVAL_FORBIDDEN" in codes(replace(f, approval=replace(f.approval, binding=same)))


def test_self_approval_allowed_by_policy_for_non_production_only() -> None:
    f = _facts(policy=TenantPolicy(production_deployments_enabled=True, allow_self_approval=True))
    same = replace(f.approval.binding, approver_id=f.requester_id)
    assert "SELF_APPROVAL_FORBIDDEN" not in codes(replace(f, approval=replace(f.approval, binding=same)))
    p = _facts(
        OrgType.PRODUCTION, policy=TenantPolicy(production_deployments_enabled=True, allow_self_approval=True)
    )
    same_p = replace(p.approval.binding, approver_id=p.requester_id)
    assert "SELF_APPROVAL_FORBIDDEN" in codes(replace(p, approval=replace(p.approval, binding=same_p)))


@pytest.mark.parametrize(
    "role,allowed",
    [
        (Role.OWNER, True),
        (Role.ADMIN, True),
        (Role.ARCHITECT, False),
        (Role.DEVELOPER, False),
        (Role.QA, False),
        (Role.VIEWER, False),
    ],
)
def test_who_may_decide(role: Role, allowed: bool) -> None:
    v = approval_request_violations(
        approver_id=uuid.uuid4(),
        approver_role=role,
        requester_id=uuid.uuid4(),
        org_type=OrgType.SANDBOX,
        policy=TenantPolicy(),
        deployment_status=DeploymentStatus.PENDING_APPROVAL,
    )
    assert (not v) is allowed


def test_decision_only_while_pending() -> None:
    v = approval_request_violations(
        approver_id=uuid.uuid4(),
        approver_role=Role.ADMIN,
        requester_id=uuid.uuid4(),
        org_type=OrgType.SANDBOX,
        policy=TenantPolicy(),
        deployment_status=DeploymentStatus.APPROVED,
    )
    assert [x.code for x in v] == ["DEPLOYMENT_NOT_PENDING"]


# ── production safeguards (owner override #1 / ADR-0002) ──
def test_production_requires_policy_flag() -> None:
    f = _facts(OrgType.PRODUCTION, policy=TenantPolicy(production_deployments_enabled=False))
    assert "PRODUCTION_DISABLED_BY_POLICY" in codes(f)


def test_production_requires_connection_flag() -> None:
    assert "PRODUCTION_CONNECTION_NOT_ENABLED" in codes(
        _facts(OrgType.PRODUCTION, connection_deploy_enabled=False)
    )


def test_production_requires_validation() -> None:
    assert "PRODUCTION_VALIDATION_MISSING" in codes(_facts(OrgType.PRODUCTION, validation=None))
    f = _facts(OrgType.PRODUCTION)
    failed = replace(f.validation, passed=False)
    assert "PRODUCTION_VALIDATION_MISSING" in codes(replace(f, validation=failed))


def test_production_validation_must_be_for_this_package_and_org() -> None:
    f = _facts(OrgType.PRODUCTION)
    assert "PRODUCTION_VALIDATION_CHECKSUM_MISMATCH" in codes(
        replace(f, validation=replace(f.validation, package_checksum="d" * 64))
    )
    assert "PRODUCTION_VALIDATION_ORG_MISMATCH" in codes(
        replace(f, validation=replace(f.validation, sf_org_id="00D000000000009AAA"))
    )
    assert "PRODUCTION_VALIDATION_NO_JOB" in codes(
        replace(f, validation=replace(f.validation, sf_job_id=None))
    )


def test_production_validation_goes_stale() -> None:
    f = _facts(OrgType.PRODUCTION)
    old = replace(f.validation, finished_at=NOW - timedelta(hours=73))
    assert "PRODUCTION_VALIDATION_STALE" in codes(replace(f, validation=old))
    longer = replace(f, validation=old, policy=TenantPolicy(True, False, validation_freshness_hours=96))
    assert "PRODUCTION_VALIDATION_STALE" not in codes(longer)


def test_freshness_is_capped_inside_salesforce_quick_deploy_window() -> None:
    assert TenantPolicy(validation_freshness_hours=10_000).effective_freshness() <= timedelta(days=9)


def test_production_requires_passing_tests_for_same_package_in_non_production() -> None:
    assert "PRODUCTION_TESTS_MISSING" in codes(_facts(OrgType.PRODUCTION, tests=None))
    f = _facts(OrgType.PRODUCTION)
    assert "PRODUCTION_TESTS_MISSING" in codes(replace(f, tests=replace(f.tests, package_checksum="e" * 64)))
    assert "PRODUCTION_TESTS_MISSING" in codes(replace(f, tests=replace(f.tests, passed=False)))
    assert "PRODUCTION_TESTS_WRONG_ENV" in codes(
        replace(f, tests=replace(f.tests, org_type=OrgType.PRODUCTION))
    )


def test_sandbox_and_dev_edition_skip_production_rules() -> None:
    for t in (OrgType.SANDBOX, OrgType.DEVELOPER_EDITION):
        assert not any(c.startswith("PRODUCTION_") for c in codes(_facts(t, policy=TenantPolicy())))

"""Which pre-flight violations kill an approval, and the forward-only project marker."""

from __future__ import annotations

import pytest

from agentforge.domain.approval import INVALIDATING_CODES, invalidates_approval
from agentforge.domain.enums import ProjectStatus
from agentforge.domain.environment import Violation
from agentforge.domain.states import project_advance_forward


def v(code: str) -> Violation:
    return Violation(code, code)


@pytest.mark.parametrize(
    "code",
    [
        "PACKAGE_TAMPERED",
        "CHECKSUM_CHANGED_AFTER_APPROVAL",
        "TARGET_CHANGED_AFTER_APPROVAL",
        "LIVE_ORG_MISMATCH",
        "APPROVAL_REVOKED",
        "SELF_APPROVAL_FORBIDDEN",
        "APPROVER_NO_LONGER_AUTHORIZED",
        "PRODUCTION_VALIDATION_CHECKSUM_MISMATCH",
        "ORG_TYPE_CHANGED",
    ],
)
def test_changes_to_what_was_approved_invalidate_the_approval(code: str) -> None:
    assert invalidates_approval([v(code)])


@pytest.mark.parametrize(
    "code",
    [
        "CONNECTION_NOT_CONNECTED",
        "LIVE_IDENTITY_UNVERIFIED",
        "PRODUCTION_DISABLED_BY_POLICY",
        "PRODUCTION_VALIDATION_STALE",
        "PRODUCTION_CONNECTION_NOT_ENABLED",
        "PRODUCTION_TESTS_MISSING",
        "TEMPLATES_UNVERIFIED",
        "ATTEMPT_ALREADY_ACTIVE",
        "SCOPES_EXCESSIVE",
        "PACKAGE_UNREADABLE",
    ],
)
def test_environmental_blocks_are_recoverable_and_keep_the_approval(code: str) -> None:
    assert not invalidates_approval([v(code)])


def test_one_invalidating_violation_among_recoverable_ones_still_invalidates() -> None:
    assert invalidates_approval([v("PRODUCTION_VALIDATION_STALE"), v("PACKAGE_TAMPERED")])
    assert not invalidates_approval([])


def test_every_invalidating_code_is_a_known_preflight_code() -> None:
    # guards against typos silently turning an invalidation into a recoverable block
    import inspect

    from agentforge.domain import approval, environment

    source = inspect.getsource(approval) + inspect.getsource(environment)
    unknown = [c for c in INVALIDATING_CODES if source.count(f'"{c}"') < 2]
    assert not unknown, unknown


def test_project_marker_only_moves_forward() -> None:
    f = project_advance_forward
    assert f(ProjectStatus.TESTED, ProjectStatus.PENDING_APPROVAL) is ProjectStatus.PENDING_APPROVAL
    assert f(ProjectStatus.PENDING_APPROVAL, ProjectStatus.DEPLOYED) is ProjectStatus.DEPLOYED
    assert f(ProjectStatus.DEPLOYED, ProjectStatus.VALIDATED) is ProjectStatus.DEPLOYED  # never backwards
    assert f(ProjectStatus.GENERATED, ProjectStatus.DEPLOYED) is ProjectStatus.GENERATED  # never skips stages
    assert f(ProjectStatus.FAILED, ProjectStatus.VALIDATED) is ProjectStatus.FAILED
    assert f(ProjectStatus.TESTED, ProjectStatus.TESTED) is ProjectStatus.TESTED

"""Explicit state machines. Illegal transitions raise; callers never assign status strings ad hoc."""

from __future__ import annotations

from enum import StrEnum
from typing import TypeVar

from agentforge.domain.enums import DeploymentStatus, ProjectStatus, SpecStatus

S = TypeVar("S", bound=StrEnum)


class IllegalTransitionError(ValueError):
    def __init__(self, machine: str, current: StrEnum, target: StrEnum) -> None:
        super().__init__(f"{machine}: illegal transition {current.value} -> {target.value}")
        self.machine, self.current, self.target = machine, current, target


DEPLOYMENT_TRANSITIONS: dict[DeploymentStatus, frozenset[DeploymentStatus]] = {
    DeploymentStatus.DRAFT: frozenset({DeploymentStatus.PENDING_APPROVAL}),
    DeploymentStatus.PENDING_APPROVAL: frozenset({DeploymentStatus.APPROVED, DeploymentStatus.REJECTED}),
    # approved -> failed covers: revocation, pre-flight block, or a failed execution that never reached deploying
    DeploymentStatus.APPROVED: frozenset({DeploymentStatus.DEPLOYING, DeploymentStatus.FAILED}),
    DeploymentStatus.DEPLOYING: frozenset({DeploymentStatus.SUCCEEDED, DeploymentStatus.FAILED}),
    DeploymentStatus.REJECTED: frozenset(),
    DeploymentStatus.SUCCEEDED: frozenset(),
    DeploymentStatus.FAILED: frozenset(),
}

SPEC_TRANSITIONS: dict[SpecStatus, frozenset[SpecStatus]] = {
    SpecStatus.DRAFT: frozenset({SpecStatus.IN_REVIEW, SpecStatus.APPROVED, SpecStatus.SUPERSEDED}),
    SpecStatus.IN_REVIEW: frozenset({SpecStatus.DRAFT, SpecStatus.APPROVED, SpecStatus.SUPERSEDED}),
    SpecStatus.APPROVED: frozenset(
        {SpecStatus.SUPERSEDED}
    ),  # approved specs are read-only except being superseded
    SpecStatus.SUPERSEDED: frozenset(),
}

# Forward progress of a project; any state may move to FAILED, and FAILED may return to an earlier stage via re-run.
_PROJECT_ORDER = [
    ProjectStatus.DRAFT,
    ProjectStatus.IN_DESIGN,
    ProjectStatus.DESIGN_APPROVED,
    ProjectStatus.GENERATED,
    ProjectStatus.VALIDATED,
    ProjectStatus.TESTED,
    ProjectStatus.PENDING_APPROVAL,
    ProjectStatus.DEPLOYED,
]


def _transition(machine: str, table: dict[S, frozenset[S]], current: S, target: S) -> S:
    if target not in table[current]:
        raise IllegalTransitionError(machine, current, target)
    return target


def deployment_transition(current: DeploymentStatus, target: DeploymentStatus) -> DeploymentStatus:
    return _transition("deployment", DEPLOYMENT_TRANSITIONS, current, target)


def spec_transition(current: SpecStatus, target: SpecStatus) -> SpecStatus:
    return _transition("agent_spec", SPEC_TRANSITIONS, current, target)


def project_can_move(current: ProjectStatus, target: ProjectStatus) -> bool:
    """Projects move forward one stage at a time, may fall back to any earlier stage (a change invalidates
    downstream work — Doc 1 §7.2), and may fail from anywhere. FAILED can restart at any stage."""
    if target is ProjectStatus.FAILED:
        return True
    if current is ProjectStatus.FAILED:
        return target is not ProjectStatus.DEPLOYED
    i, j = _PROJECT_ORDER.index(current), _PROJECT_ORDER.index(target)
    return j <= i + 1


def project_transition(current: ProjectStatus, target: ProjectStatus) -> ProjectStatus:
    if current is target:
        return target
    if not project_can_move(current, target):
        raise IllegalTransitionError("project", current, target)
    return target


def project_advance_forward(current: ProjectStatus, target: ProjectStatus) -> ProjectStatus:
    """Best-effort progress marker: move to ``target`` only if that is strictly forward and legal, else stay put.

    Used where a side effect (validation passed, deployment succeeded) should advance the project but must never
    drag a later-stage project backwards or raise.
    """
    if current is ProjectStatus.FAILED or current not in _PROJECT_ORDER or target not in _PROJECT_ORDER:
        return current
    if _PROJECT_ORDER.index(target) > _PROJECT_ORDER.index(current) and project_can_move(current, target):
        return target
    return current

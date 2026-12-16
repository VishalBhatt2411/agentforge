"""Salesforce environment classification and production safeguards (ADR-0002). Pure domain logic."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from agentforge.domain.enums import OrgType

# Salesforce keeps a successful check-only validation quick-deployable for 10 days; stay safely inside it.
MAX_VALIDATION_FRESHNESS_HOURS = 9 * 24
DEFAULT_VALIDATION_FRESHNESS_HOURS = 72
DEVELOPER_EDITION_TYPE = "Developer Edition"


def classify_org(*, is_sandbox: bool, organization_type: str | None) -> OrgType:
    """Derive the environment class from facts reported by the org itself (never from client input)."""
    if is_sandbox:
        return OrgType.SANDBOX
    if (organization_type or "").strip().lower() == DEVELOPER_EDITION_TYPE.lower():
        return OrgType.DEVELOPER_EDITION
    return OrgType.PRODUCTION


def login_host_for(declared: OrgType) -> str:
    """OAuth login host for a *declared* environment; the verified type is checked after the token exchange."""
    return "https://test.salesforce.com" if declared is OrgType.SANDBOX else "https://login.salesforce.com"


def can_run_agent_tests(org_type: OrgType) -> bool:
    """Agent tests can mutate data, so they never run in production (Doc 1 §14.3)."""
    return org_type is not OrgType.PRODUCTION


def is_production(org_type: OrgType) -> bool:
    return org_type is OrgType.PRODUCTION


@dataclass(frozen=True)
class TenantPolicy:
    production_deployments_enabled: bool = False
    allow_self_approval: bool = False
    validation_freshness_hours: int = DEFAULT_VALIDATION_FRESHNESS_HOURS

    def effective_freshness(self) -> timedelta:
        hours = max(1, min(self.validation_freshness_hours, MAX_VALIDATION_FRESHNESS_HOURS))
        return timedelta(hours=hours)


@dataclass(frozen=True)
class ValidationEvidence:
    """A check-only Salesforce validation of an exact package against an exact org."""

    passed: bool
    package_checksum: str
    sf_org_id: str
    sf_job_id: str | None
    finished_at: datetime | None


@dataclass(frozen=True)
class TestEvidence:
    __test__ = False

    passed: bool
    package_checksum: str
    org_type: OrgType


@dataclass(frozen=True)
class Violation:
    code: str
    message: str


def production_violations(
    *,
    policy: TenantPolicy,
    connection_deploy_enabled: bool,
    package_checksum: str,
    sf_org_id: str,
    validation: ValidationEvidence | None,
    tests: TestEvidence | None,
    now: datetime | None = None,
) -> list[Violation]:
    """All conditions that must hold before a production deployment may be requested/executed (ADR-0002)."""
    now = now or datetime.now(UTC)
    found: list[Violation] = []
    if not policy.production_deployments_enabled:
        found.append(
            Violation(
                "PRODUCTION_DISABLED_BY_POLICY", "Production deployments are disabled for this organization."
            )
        )
    if not connection_deploy_enabled:
        found.append(
            Violation(
                "PRODUCTION_CONNECTION_NOT_ENABLED",
                "Deployments are not enabled on this production connection.",
            )
        )
    if validation is None or not validation.passed:
        found.append(
            Violation(
                "PRODUCTION_VALIDATION_MISSING",
                "A successful check-only validation against this org is required.",
            )
        )
    else:
        if validation.package_checksum != package_checksum:
            found.append(
                Violation(
                    "PRODUCTION_VALIDATION_CHECKSUM_MISMATCH",
                    "The validation was run for a different package.",
                )
            )
        if validation.sf_org_id != sf_org_id:
            found.append(
                Violation(
                    "PRODUCTION_VALIDATION_ORG_MISMATCH", "The validation was run against a different org."
                )
            )
        if not validation.sf_job_id:
            found.append(
                Violation(
                    "PRODUCTION_VALIDATION_NO_JOB", "The validation has no Salesforce job id to quick-deploy."
                )
            )
        if validation.finished_at is None or now - validation.finished_at > policy.effective_freshness():
            found.append(
                Violation(
                    "PRODUCTION_VALIDATION_STALE",
                    "The validation is older than the freshness window; re-validate.",
                )
            )
    if tests is None or not tests.passed or tests.package_checksum != package_checksum:
        found.append(
            Violation(
                "PRODUCTION_TESTS_MISSING",
                "Agent tests must pass for this exact package in a non-production org.",
            )
        )
    elif tests.org_type is OrgType.PRODUCTION:
        found.append(Violation("PRODUCTION_TESTS_WRONG_ENV", "Agent tests must not be run in production."))
    return found


_CHECKSUM_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ012345"


def to_18_char_id(sf_id: str) -> str:
    """Normalise a 15-character Salesforce id to its case-insensitive 18-character form (idempotent)."""
    if len(sf_id) == 18:
        return sf_id
    if len(sf_id) != 15 or not sf_id.isalnum():
        raise ValueError("not a Salesforce id")
    suffix = ""
    for chunk in (sf_id[0:5], sf_id[5:10], sf_id[10:15]):
        suffix += _CHECKSUM_ALPHABET[sum(1 << i for i, c in enumerate(chunk) if c.isupper())]
    return sf_id + suffix

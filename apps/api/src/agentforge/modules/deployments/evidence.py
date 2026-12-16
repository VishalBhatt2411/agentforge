"""Evidence a deployment is bound to: check-only validation, passing agent tests, template verification.

Request time picks the *best current* evidence and binds its ids. Execution time re-reads exactly the **bound** rows
(fresh) and re-judges them, so evidence can never be swapped or go stale unnoticed.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from agentforge.db.models import Package, TestRun, ValidationRun
from agentforge.domain.enums import OrgType
from agentforge.domain.environment import TestEvidence, ValidationEvidence


@dataclass(frozen=True)
class Evidence:
    validation: ValidationEvidence | None
    validation_run_id: uuid.UUID | None
    validation_sf_job_id: str | None
    tests: TestEvidence | None
    test_run_id: uuid.UUID | None
    templates_deployable: bool


def templates_deployable(session: Session, pkg: Package) -> bool:
    """ADR-0010: unverified templates may only be deployed once the CLI has accepted this exact package."""
    if not pkg.unverified_templates:
        return True
    return (
        session.execute(
            select(ValidationRun.id).where(
                ValidationRun.package_checksum == pkg.checksum,
                ValidationRun.kind == "cli_agent_validate",
                ValidationRun.status == "passed",
            )
        ).first()
        is not None
    )


def validation_evidence(run: ValidationRun | None) -> ValidationEvidence | None:
    if run is None or run.kind != "cli_deploy_validate":
        return None
    return ValidationEvidence(
        passed=run.status == "passed",
        package_checksum=run.package_checksum,
        sf_org_id=run.sf_org_id or "",
        sf_job_id=run.sf_job_id,
        finished_at=run.finished_at,
    )


def tests_evidence(run: TestRun | None) -> TestEvidence | None:
    if run is None:
        return None
    return TestEvidence(
        passed=run.status == "passed", package_checksum=run.package_checksum, org_type=OrgType(run.org_type)
    )


def latest_validation(session: Session, *, checksum: str, sf_org_id: str) -> ValidationRun | None:
    return session.execute(
        select(ValidationRun)
        .where(
            ValidationRun.package_checksum == checksum,
            ValidationRun.sf_org_id == sf_org_id,
            ValidationRun.kind == "cli_deploy_validate",
            ValidationRun.status == "passed",
            ValidationRun.sf_job_id.is_not(None),
        )
        .order_by(ValidationRun.finished_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def latest_passing_tests(session: Session, *, checksum: str) -> TestRun | None:
    return session.execute(
        select(TestRun)
        .where(TestRun.package_checksum == checksum, TestRun.status == "passed")
        .order_by(TestRun.finished_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def current(session: Session, pkg: Package, *, sf_org_id: str) -> Evidence:
    """Best current evidence for a *new* request."""
    v = latest_validation(session, checksum=pkg.checksum, sf_org_id=sf_org_id)
    t = latest_passing_tests(session, checksum=pkg.checksum)
    return Evidence(
        validation_evidence(v),
        v.id if v else None,
        v.sf_job_id if v else None,
        tests_evidence(t),
        t.id if t else None,
        templates_deployable(session, pkg),
    )


def bound(
    session: Session, pkg: Package, *, validation_run_id: uuid.UUID | None, test_run_id: uuid.UUID | None
) -> Evidence:
    """Fresh read of exactly the rows a deployment was bound to."""
    v = (
        session.execute(
            select(ValidationRun).where(ValidationRun.id == validation_run_id)
        ).scalar_one_or_none()
        if validation_run_id
        else None
    )
    t = (
        session.execute(select(TestRun).where(TestRun.id == test_run_id)).scalar_one_or_none()
        if test_run_id
        else None
    )
    return Evidence(
        validation_evidence(v),
        v.id if v else None,
        v.sf_job_id if v else None,
        tests_evidence(t),
        t.id if t else None,
        templates_deployable(session, pkg),
    )

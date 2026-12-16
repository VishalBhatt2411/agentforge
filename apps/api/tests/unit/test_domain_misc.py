from __future__ import annotations

import base64

import pytest
from pydantic import ValidationError

from agentforge.core.crypto import CryptoError, EnvelopeCipher, LocalKeyProvider
from agentforge.core.logging import redact, redact_obj
from agentforge.domain.checksum import normalize_text, package_checksum, sha256_hex
from agentforge.domain.enums import DeploymentStatus, OrgType, ProjectStatus, Role, SpecStatus
from agentforge.domain.environment import can_run_agent_tests, classify_org, login_host_for
from agentforge.domain.permissions import ROLE_PERMISSIONS, Permission, has_permission
from agentforge.domain.spec import AgentSpec, is_valid_api_name
from agentforge.domain.states import (
    IllegalTransitionError,
    deployment_transition,
    project_transition,
    spec_transition,
)


# ── environments ──
def test_classification_is_derived_from_org_facts() -> None:
    assert classify_org(is_sandbox=True, organization_type="Enterprise Edition") is OrgType.SANDBOX
    assert classify_org(is_sandbox=False, organization_type="Developer Edition") is OrgType.DEVELOPER_EDITION
    assert classify_org(is_sandbox=False, organization_type="Enterprise Edition") is OrgType.PRODUCTION
    assert (
        classify_org(is_sandbox=False, organization_type=None) is OrgType.PRODUCTION
    )  # unknown => most restrictive


def test_login_hosts_and_test_rules() -> None:
    assert login_host_for(OrgType.SANDBOX) == "https://test.salesforce.com"
    assert login_host_for(OrgType.PRODUCTION) == "https://login.salesforce.com"
    assert can_run_agent_tests(OrgType.SANDBOX) and can_run_agent_tests(OrgType.DEVELOPER_EDITION)
    assert not can_run_agent_tests(OrgType.PRODUCTION)


# ── permission matrix (CLAUDE.md §4) ──
def test_six_roles_exactly() -> None:
    assert {r.value for r in Role} == {"OWNER", "ADMIN", "ARCHITECT", "DEVELOPER", "QA", "VIEWER"}
    assert set(ROLE_PERMISSIONS) == set(Role)


@pytest.mark.parametrize(
    "perm,roles",
    [
        (Permission.DEPLOYMENTS_APPROVE, {Role.OWNER, Role.ADMIN}),
        (Permission.POLICY_MANAGE, {Role.OWNER}),
        (Permission.SPECS_APPROVE, {Role.ARCHITECT}),
        (Permission.SPECS_EDIT, {Role.ARCHITECT}),
        (Permission.DEPLOYMENTS_REQUEST, {Role.ARCHITECT, Role.DEVELOPER}),
        (Permission.GENERATE_RUN, {Role.ARCHITECT, Role.DEVELOPER, Role.QA}),
        (Permission.CONNECTIONS_MANAGE, {Role.OWNER, Role.ADMIN, Role.ARCHITECT}),
        (Permission.PROJECTS_WRITE, {Role.OWNER, Role.ADMIN, Role.ARCHITECT, Role.DEVELOPER}),
        (Permission.AUDIT_READ, {Role.OWNER, Role.ADMIN}),
        (Permission.READ, set(Role)),
    ],
)
def test_matrix(perm: Permission, roles: set[Role]) -> None:
    assert {r for r in Role if has_permission(r, perm)} == roles


def test_requesting_and_approving_are_disjoint_duties() -> None:
    assert not any(
        has_permission(r, Permission.DEPLOYMENTS_APPROVE)
        and has_permission(r, Permission.DEPLOYMENTS_REQUEST)
        for r in Role
    )


# ── state machines ──
def test_deployment_machine() -> None:
    s = deployment_transition(DeploymentStatus.DRAFT, DeploymentStatus.PENDING_APPROVAL)
    s = deployment_transition(s, DeploymentStatus.APPROVED)
    s = deployment_transition(s, DeploymentStatus.DEPLOYING)
    assert deployment_transition(s, DeploymentStatus.SUCCEEDED) is DeploymentStatus.SUCCEEDED
    for bad in [
        (DeploymentStatus.DRAFT, DeploymentStatus.APPROVED),
        (DeploymentStatus.REJECTED, DeploymentStatus.APPROVED),
        (DeploymentStatus.FAILED, DeploymentStatus.DEPLOYING),
        (DeploymentStatus.SUCCEEDED, DeploymentStatus.DRAFT),
        (DeploymentStatus.PENDING_APPROVAL, DeploymentStatus.DEPLOYING),
    ]:
        with pytest.raises(IllegalTransitionError):
            deployment_transition(*bad)


def test_spec_machine_makes_approved_read_only() -> None:
    assert spec_transition(SpecStatus.APPROVED, SpecStatus.SUPERSEDED) is SpecStatus.SUPERSEDED
    for target in (SpecStatus.DRAFT, SpecStatus.IN_REVIEW):
        with pytest.raises(IllegalTransitionError):
            spec_transition(SpecStatus.APPROVED, target)


def test_project_machine() -> None:
    assert project_transition(ProjectStatus.DRAFT, ProjectStatus.IN_DESIGN) is ProjectStatus.IN_DESIGN
    assert (
        project_transition(ProjectStatus.TESTED, ProjectStatus.IN_DESIGN) is ProjectStatus.IN_DESIGN
    )  # change invalidates downstream
    assert project_transition(ProjectStatus.VALIDATED, ProjectStatus.FAILED) is ProjectStatus.FAILED
    with pytest.raises(IllegalTransitionError):
        project_transition(ProjectStatus.DRAFT, ProjectStatus.DEPLOYED)
    with pytest.raises(IllegalTransitionError):
        project_transition(ProjectStatus.FAILED, ProjectStatus.DEPLOYED)


# ── checksum determinism ──
def test_package_checksum_is_order_independent_and_sensitive() -> None:
    files = {"b.txt": sha256_hex(b"b"), "a.txt": sha256_hex(b"a")}
    base = package_checksum(files=files, api_version="68.0", template_set={"t": "1.0.0"})
    assert base == package_checksum(
        files=dict(reversed(files.items())), api_version="68.0", template_set={"t": "1.0.0"}
    )
    assert base != package_checksum(files=files, api_version="67.0", template_set={"t": "1.0.0"})
    assert base != package_checksum(files=files, api_version="68.0", template_set={"t": "1.0.1"})
    assert base != package_checksum(
        files={**files, "c.txt": sha256_hex(b"c")}, api_version="68.0", template_set={"t": "1.0.0"}
    )


def test_normalize_text() -> None:
    assert normalize_text(b"\xef\xbb\xbfa\r\nb\rc\n") == b"a\nb\nc\n"


# ── canonical spec ──
def _spec(**over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "agent": {
            "developer_name": "SalesProductivityAgent",
            "label": "Sales Productivity Agent",
            "purpose": "Help sales",
            "target_api_version": "68.0",
        },
        "components": [
            {
                "key": "opp",
                "label": "Opp",
                "purpose": "Summarize",
                "instructions": ["Be brief."],
                "actions": ["get_opp"],
            }
        ],
        "actions": [{"key": "get_opp", "label": "Get opp", "description": "Fetch", "implementation": "flow"}],
        "guardrails": ["Never invent values"],
    }
    base.update(over)
    return base


def test_valid_spec_roundtrips() -> None:
    spec = AgentSpec.model_validate(_spec())
    assert spec.schema_version == "1.0" and AgentSpec.model_validate(spec.model_dump()) == spec


@pytest.mark.parametrize(
    "name,ok",
    [
        ("SalesAgent", True),
        ("A", True),
        ("Sales_Agent", True),
        ("Sales__Agent", False),
        ("Sales_", False),
        ("1Agent", False),
        ("Sales-Agent", False),
        ("A" * 81, False),
    ],
)
def test_api_names(name: str, ok: bool) -> None:
    assert is_valid_api_name(name) is ok


def test_spec_rejects_unknown_fields_dangling_refs_and_unconfirmed_mutations() -> None:
    with pytest.raises(ValidationError):
        AgentSpec.model_validate(_spec(unexpected=1))
    with pytest.raises(ValidationError, match="unknown actions"):
        AgentSpec.model_validate(_spec(actions=[]))
    bad = [
        {"key": "get_opp", "label": "x", "description": "x", "implementation": "flow", "mutates_data": True}
    ]
    with pytest.raises(ValidationError, match="must require confirmation"):
        AgentSpec.model_validate(_spec(actions=bad))
    with pytest.raises(ValidationError):
        AgentSpec.model_validate(
            _spec(
                agent={
                    "developer_name": "Bad__Name",
                    "label": "x",
                    "purpose": "x",
                    "target_api_version": "68.0",
                }
            )
        )


# ── crypto & redaction ──
def test_envelope_roundtrip_aad_and_tamper() -> None:
    cipher = EnvelopeCipher(LocalKeyProvider(b"k" * 32))
    blob = cipher.encrypt(b'{"refresh_token":"abc"}', aad=b"conn-1")
    assert b"abc" not in blob
    assert cipher.decrypt(blob, aad=b"conn-1") == b'{"refresh_token":"abc"}'
    with pytest.raises(CryptoError):
        cipher.decrypt(blob, aad=b"conn-2")  # bound to its owner
    with pytest.raises(CryptoError):
        cipher.decrypt(blob[:-8] + b'AAAAAA"}', aad=b"conn-1")
    other = EnvelopeCipher(LocalKeyProvider(b"z" * 32))
    with pytest.raises(CryptoError):
        other.decrypt(blob, aad=b"conn-1")


def test_rewrap_rotates_key_without_exposing_plaintext() -> None:
    old, new = EnvelopeCipher(LocalKeyProvider(b"a" * 32, "k1")), LocalKeyProvider(b"b" * 32, "k2")
    blob = old.encrypt(b"secret", aad=b"x")
    rewrapped = old.rewrap(blob, aad=b"x", new_provider=new)
    assert EnvelopeCipher(new).decrypt(rewrapped, aad=b"x") == b"secret"
    with pytest.raises(CryptoError):
        old.decrypt(rewrapped, aad=b"x")


def test_redaction() -> None:
    assert "abc123def456" not in redact("Authorization: Bearer abc123def456ghi")
    assert "SECRETVALUE" not in redact("client_secret=SECRETVALUE&x=1")
    assert "00Dxx0000001234!AQEAQabcdefghijklmnopqrstuvwxyz" not in redact(
        "sid 00Dxx0000001234!AQEAQabcdefghijklmnopqrstuvwxyz ok"
    )
    assert "tok-123456789" not in str(
        redact_obj(
            {"access_token": "tok-123456789", "nested": [{"password": "hunter2hunter2"}], "ok": "fine"}
        )
    ) and "hunter2hunter2" not in str(redact_obj({"nested": [{"password": "hunter2hunter2"}]}))
    assert redact_obj({"ok": "fine"}) == {"ok": "fine"}
    assert base64.b64decode(base64.b64encode(b"x")) == b"x"

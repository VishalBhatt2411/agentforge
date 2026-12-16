"""Role → permission matrix (CLAUDE.md §4). Pure data + pure functions; no framework imports."""

from __future__ import annotations

from enum import StrEnum

from agentforge.domain.enums import Role


class Permission(StrEnum):
    ORG_MANAGE = "org.manage"
    MEMBERS_MANAGE = "members.manage"
    POLICY_MANAGE = "policy.manage"
    CONNECTIONS_MANAGE = "connections.manage"
    PROJECTS_WRITE = "projects.write"
    SPECS_EDIT = "specs.edit"
    SPECS_APPROVE = "specs.approve"
    GENERATE_RUN = "generate.run"
    DEPLOYMENTS_REQUEST = "deployments.request"
    DEPLOYMENTS_APPROVE = "deployments.approve"
    AUDIT_READ = "audit.read"
    READ = "read"


_ALL_READ = {Permission.READ}

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: frozenset(
        {
            Permission.ORG_MANAGE,
            Permission.MEMBERS_MANAGE,
            Permission.POLICY_MANAGE,
            Permission.CONNECTIONS_MANAGE,
            Permission.PROJECTS_WRITE,
            Permission.DEPLOYMENTS_APPROVE,
            Permission.AUDIT_READ,
            *_ALL_READ,
        }
    ),
    Role.ADMIN: frozenset(
        {
            Permission.ORG_MANAGE,
            Permission.MEMBERS_MANAGE,
            Permission.CONNECTIONS_MANAGE,
            Permission.PROJECTS_WRITE,
            Permission.DEPLOYMENTS_APPROVE,
            Permission.AUDIT_READ,
            *_ALL_READ,
        }
    ),
    Role.ARCHITECT: frozenset(
        {
            Permission.CONNECTIONS_MANAGE,
            Permission.PROJECTS_WRITE,
            Permission.SPECS_EDIT,
            Permission.SPECS_APPROVE,
            Permission.GENERATE_RUN,
            Permission.DEPLOYMENTS_REQUEST,
            *_ALL_READ,
        }
    ),
    Role.DEVELOPER: frozenset(
        {
            Permission.PROJECTS_WRITE,
            Permission.GENERATE_RUN,
            Permission.DEPLOYMENTS_REQUEST,
            *_ALL_READ,
        }
    ),
    Role.QA: frozenset({Permission.GENERATE_RUN, *_ALL_READ}),
    Role.VIEWER: frozenset(_ALL_READ),
}


def permissions_for(role: Role) -> frozenset[Permission]:
    return ROLE_PERMISSIONS[role]


def has_permission(role: Role, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS[role]

/**
 * UI-side mirror of the role → permission matrix in `apps/api/src/agentforge/domain/permissions.py`.
 * ONLY for hiding/disabling controls. The backend enforces every permission; never treat this as authorization.
 */
export const ROLES = ["OWNER", "ADMIN", "ARCHITECT", "DEVELOPER", "QA", "VIEWER"] as const;
export type Role = (typeof ROLES)[number];

export const PERMISSIONS = [
  "org.manage",
  "members.manage",
  "policy.manage",
  "connections.manage",
  "projects.write",
  "specs.edit",
  "specs.approve",
  "generate.run",
  "deployments.request",
  "deployments.approve",
  "audit.read",
  "read",
] as const;
export type Permission = (typeof PERMISSIONS)[number];

export const ROLE_PERMISSIONS: Readonly<Record<Role, ReadonlySet<Permission>>> = {
  OWNER: new Set<Permission>([
    "org.manage",
    "members.manage",
    "policy.manage",
    "connections.manage",
    "projects.write",
    "deployments.approve",
    "audit.read",
    "read",
  ]),
  ADMIN: new Set<Permission>([
    "org.manage",
    "members.manage",
    "connections.manage",
    "projects.write",
    "deployments.approve",
    "audit.read",
    "read",
  ]),
  ARCHITECT: new Set<Permission>([
    "connections.manage",
    "projects.write",
    "specs.edit",
    "specs.approve",
    "generate.run",
    "deployments.request",
    "read",
  ]),
  DEVELOPER: new Set<Permission>(["projects.write", "generate.run", "deployments.request", "read"]),
  QA: new Set<Permission>(["generate.run", "read"]),
  VIEWER: new Set<Permission>(["read"]),
};

export function isRole(v: unknown): v is Role {
  return typeof v === "string" && (ROLES as readonly string[]).includes(v);
}

export function can(role: Role | null | undefined, permission: Permission): boolean {
  if (!role) return false;
  return ROLE_PERMISSIONS[role].has(permission);
}

/** Roles that may run/reconcile deployments (mirrors `_can_run` in the API: request OR approve). */
export function canRunDeployments(role: Role | null | undefined): boolean {
  return can(role, "deployments.request") || can(role, "deployments.approve");
}

export const PERMISSION_LABELS: Readonly<Record<Permission, string>> = {
  "org.manage": "Manage organization",
  "members.manage": "Manage members & invitations",
  "policy.manage": "Manage tenant policy & production enablement",
  "connections.manage": "Manage Salesforce connections",
  "projects.write": "Create projects & requirements",
  "specs.edit": "Edit agent specs & analyses",
  "specs.approve": "Approve agent specs",
  "generate.run": "Generate, validate & test",
  "deployments.request": "Request deployments",
  "deployments.approve": "Approve / reject / revoke deployments",
  "audit.read": "Read audit log",
  read: "Read everything in the organization",
};

export const ROLE_DESCRIPTIONS: Readonly<Record<Role, string>> = {
  OWNER: "Full control, including tenant policy and production enablement.",
  ADMIN: "Manages members and connections; approves deployments. Cannot change tenant policy.",
  ARCHITECT: "Designs, edits and approves agent specs; generates, validates and requests deployments.",
  DEVELOPER: "Creates projects; generates, validates and requests deployments.",
  QA: "Generates tests, runs validations and tests.",
  VIEWER: "Read-only access.",
};

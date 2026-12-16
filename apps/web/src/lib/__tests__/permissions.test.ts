import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { PERMISSIONS, ROLES, ROLE_PERMISSIONS, can, canRunDeployments, type Permission, type Role } from "@/lib/permissions";

/** Hard-coded expectation taken from CLAUDE.md §4 / domain/permissions.py. A change to either side must be deliberate. */
const EXPECTED: Record<Role, Permission[]> = {
  OWNER: ["org.manage", "members.manage", "policy.manage", "connections.manage", "projects.write", "deployments.approve", "audit.read", "read"],
  ADMIN: ["org.manage", "members.manage", "connections.manage", "projects.write", "deployments.approve", "audit.read", "read"],
  ARCHITECT: ["connections.manage", "projects.write", "specs.edit", "specs.approve", "generate.run", "deployments.request", "read"],
  DEVELOPER: ["projects.write", "generate.run", "deployments.request", "read"],
  QA: ["generate.run", "read"],
  VIEWER: ["read"],
};

describe("can() matrix", () => {
  for (const role of ROLES) {
    for (const perm of PERMISSIONS) {
      it(`${role} ${EXPECTED[role].includes(perm) ? "can" : "cannot"} ${perm}`, () => {
        expect(can(role, perm)).toBe(EXPECTED[role].includes(perm));
      });
    }
  }

  it("denies everything without a role", () => {
    for (const p of PERMISSIONS) {
      expect(can(null, p)).toBe(false);
      expect(can(undefined, p)).toBe(false);
    }
  });

  it("keeps the key separations of duty", () => {
    expect(can("OWNER", "deployments.request")).toBe(false);
    expect(can("OWNER", "specs.approve")).toBe(false);
    expect(can("ADMIN", "policy.manage")).toBe(false);
    expect(can("ARCHITECT", "deployments.approve")).toBe(false);
  });

  it("allows running deployments for requesters and approvers only", () => {
    expect(ROLES.filter((r) => canRunDeployments(r))).toEqual(["OWNER", "ADMIN", "ARCHITECT", "DEVELOPER"]);
  });
});

describe("parity with the backend source of truth", () => {
  const file = resolve(__dirname, "../../../../api/src/agentforge/domain/permissions.py");
  it.skipIf(!existsSync(file))("matches apps/api domain/permissions.py", () => {
    const src = readFileSync(file, "utf8");
    const names = new Map<string, string>();
    for (const m of src.matchAll(/^\s{4}([A-Z_]+) = "([a-z.]+)"/gm)) names.set(m[1] ?? "", m[2] ?? "");
    expect([...names.values()].sort()).toEqual([...PERMISSIONS].sort());
    for (const role of ROLES) {
      const block = src.match(new RegExp(`Role\\.${role}: frozenset\\(([\\s\\S]*?)\\n    \\),?\\n|Role\\.${role}: frozenset\\(([^\\n]*)\\),`));
      const body = (block?.[1] ?? block?.[2] ?? "") as string;
      const perms = new Set<string>();
      for (const m of body.matchAll(/Permission\.([A-Z_]+)/g)) perms.add(names.get(m[1] ?? "") ?? "?");
      if (body.includes("_ALL_READ")) perms.add("read");
      expect([...perms].sort(), role).toEqual([...ROLE_PERMISSIONS[role]].sort());
    }
  });
});

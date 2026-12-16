import { describe, expect, it } from "vitest";
import { nextStepFor } from "@/features/projects/workspace";
import { can, type Role } from "@/lib/permissions";

const as = (role: Role) => (p: Parameters<typeof can>[1]) => can(role, p);

describe("nextStepFor", () => {
  it("words the hint for the role that can act when the viewer cannot", () => {
    expect(nextStepFor("draft", as("OWNER"))?.forWho).toBe("an Architect, Developer or QA");
    expect(nextStepFor("in_design", as("DEVELOPER"))?.forWho).toBe("an Architect");
    expect(nextStepFor("pending_approval", as("ARCHITECT"))?.forWho).toBe("an Owner or Admin");
  });

  it("is a plain hint when the viewer can do the step", () => {
    expect(nextStepFor("draft", as("QA"))?.forWho).toBeNull();
    expect(nextStepFor("in_design", as("ARCHITECT"))?.forWho).toBeNull();
    expect(nextStepFor("pending_approval", as("ADMIN"))?.forWho).toBeNull();
  });

  it("has no role qualifier for terminal states and returns null for unknown ones", () => {
    expect(nextStepFor("deployed", as("VIEWER"))?.forWho).toBeNull();
    expect(nextStepFor("nonsense", as("OWNER"))).toBeNull();
  });
});

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EnvironmentBadge } from "@/components/EnvironmentBadge";
import { StatusBadge } from "@/components/StatusBadge";
import { ENV_META, STATUS_META, isKnownStatus, statusMeta } from "@/lib/status";

const openapi = JSON.parse(readFileSync(resolve(__dirname, "../../../openapi.json"), "utf8")) as { components: { schemas: Record<string, { enum?: string[] }> } };
const enumOf = (name: string): string[] => openapi.components.schemas[name]?.enum ?? [];

// Statuses that are plain strings in OpenAPI; values mirror apps/api/.../domain/enums.py.
const BACKEND_STRING_STATUSES = [
  // RequirementStatus, PackageStatus, RunStatus, DeploymentStatus, ApprovalDecision, AttemptStatus, JobStatus, TemplateStatus, TemplateVerification
  "draft", "analyzed", "generated", "valid", "invalid", "superseded", "queued", "running", "passed", "failed", "error",
  "pending_approval", "approved", "rejected", "deploying", "succeeded", "blocked", "completed", "cancelled",
  "active", "deprecated", "disabled", "unverified", "cli_verified",
];

describe("StatusBadge mapping completeness", () => {
  it("covers every OpenAPI status enum", () => {
    for (const name of ["ConnectionStatus", "MembershipStatus", "ProjectStatus", "SpecStatus"]) {
      expect(enumOf(name).length, name).toBeGreaterThan(0);
      for (const v of enumOf(name)) expect(isKnownStatus(v), `${name}.${v}`).toBe(true);
    }
  });
  it("covers every backend status string", () => {
    for (const v of BACKEND_STRING_STATUSES) expect(isKnownStatus(v), v).toBe(true);
  });
  it("maps the same word to the same tone everywhere (failed is always danger, passed/succeeded success)", () => {
    expect(statusMeta("failed").tone).toBe("danger");
    expect(statusMeta("succeeded").tone).toBe("success");
    expect(statusMeta("passed").tone).toBe("success");
    expect(statusMeta("rejected").tone).toBe("danger");
  });
  it("falls back to neutral for unknown values and still renders them as text", () => {
    expect(statusMeta("something_new").tone).toBe("neutral");
    render(<StatusBadge status="something_new" />);
    expect(screen.getByText(/something new/i)).toBeInTheDocument();
  });
  it("every entry has a label, tone and icon", () => {
    for (const [k, m] of Object.entries(STATUS_META)) {
      expect(m.label, k).toBeTruthy();
      expect(m.tone, k).toBeTruthy();
      expect(m.icon, k).toBeTruthy();
    }
  });
  it("conveys status with text, not colour alone", () => {
    render(<StatusBadge status="failed" />);
    expect(screen.getByText("Failed")).toBeInTheDocument();
  });
});

describe("EnvironmentBadge mapping completeness", () => {
  it("covers every OpenAPI OrgType", () => {
    const types = enumOf("OrgType");
    expect(types.sort()).toEqual(Object.keys(ENV_META).sort());
  });
  it("renders a distinct label per environment, production prominently", () => {
    const labels = new Set<string>();
    for (const t of enumOf("OrgType")) {
      const { unmount } = render(<EnvironmentBadge orgType={t} />);
      labels.add(ENV_META[t as keyof typeof ENV_META].label);
      expect(screen.getByText(ENV_META[t as keyof typeof ENV_META].label)).toBeInTheDocument();
      unmount();
    }
    expect(labels.size).toBe(3);
    expect(ENV_META.production.tone).toBe("prod");
  });
});

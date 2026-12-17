import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { expectNoA11yViolations } from "@/test/a11y";
import { DecisionDialog, type BindingFacts } from "../deployments/decision-dialog";
import { SpecEditor } from "../projects/spec-editor";
import { newAction, newComponent, newDataRequirement, newInput, type SpecDraft } from "../projects/spec-model";
import { RoleChip } from "../shell/role-chip";

const facts: BindingFacts = {
  deploymentId: "11111111-2222-3333-4444-555555555555",
  packageChecksum: "a3f1c9d2e4b5a6978877665544332211aabbccddeeff00112233445566778899",
  sfOrgId: "00D5g000001ABCDEAA",
  orgType: "production",
  connectionLabel: "Acme Prod",
  orgName: "Acme Corporation",
};

describe("DecisionDialog accessibility", () => {
  it.each(["approve", "reject", "revoke", "execute"] as const)("%s has no axe violations (valid definition lists, labelled fields)", async (kind) => {
    render(<DecisionDialog kind={kind} open onOpenChange={() => {}} facts={facts} pending={false} error={null} onConfirm={() => {}} />);
    await expectNoA11yViolations(screen.getByRole("dialog"));
  });
});

describe("RoleChip", () => {
  it("announces what the badge is, not just the role", () => {
    const role = "ARCHITECT" as const;
    render(<RoleChip role={role} />);
    expect(screen.getByText(/Your role:/)).toHaveClass("sr-only");
    expect(screen.getByText("ARCHITECT").closest("span")).toHaveTextContent("Your role: ARCHITECT");
  });
});

function draft(): SpecDraft {
  const a1 = { ...newAction(), key: "get_account", label: "Get account", inputs: [{ ...newInput(), name: "id" }], outputs: [{ ...newInput(), name: "name" }] };
  const a2 = { ...newAction(), key: "close_case", label: "Close case", inputs: [{ ...newInput(), name: "case_id" }], outputs: [] };
  const c = { ...newComponent(), key: "main", label: "Main", data_requirements: [newDataRequirement()], actions: ["get_account"] };
  return {
    schema_version: "1.0",
    agent: { developer_name: "Helper", label: "Helper", purpose: "Help", agent_family: "internal", target_api_version: "64.0" },
    components: [c, { ...newComponent(), key: "second", label: "Second" }],
    actions: [a1, a2],
    guardrails: ["Never delete records"],
    assumptions: [],
    unresolved_questions: [],
  };
}

describe("SpecEditor accessibility", () => {
  it("has no axe violations", async () => {
    const { container } = render(<SpecEditor draft={draft()} onChange={() => {}} errors={{}} />);
    await expectNoA11yViolations(container);
  });

  it("tells repeated groups and buttons apart by the action/component they belong to", () => {
    render(<SpecEditor draft={draft()} onChange={() => {}} errors={{}} />);
    // Two actions each have an "Inputs" list: the groups and their buttons must be distinguishable.
    expect(screen.getByRole("group", { name: "Inputs of action 1" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Inputs of action 2" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add input to action 2" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove input 1 of action 1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove output 1 of action 1" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Instructions of component 2" })).toBeInTheDocument();
    const g = screen.getByRole("group", { name: "Data requirements of component 1" });
    expect(within(g).getByRole("button", { name: "Remove data requirement 1 of component 1" })).toBeInTheDocument();
  });
});

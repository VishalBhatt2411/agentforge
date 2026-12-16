import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { parseApiError } from "@/lib/api/errors";
import { DecisionDialog, productionPhrase, type BindingFacts } from "../decision-dialog";

const CHECKSUM = "a3f1c9d2e4b5a6978877665544332211aabbccddeeff00112233445566778899";
const base: BindingFacts = {
  deploymentId: "11111111-2222-3333-4444-555555555555",
  packageChecksum: CHECKSUM,
  sfOrgId: "00D5g000001ABCDEAA",
  orgType: "sandbox",
  connectionLabel: "Acme UAT",
  orgName: "Acme UAT",
};
const prod: BindingFacts = { ...base, orgType: "production", connectionLabel: "Acme Prod", orgName: "Acme Corporation" };

function setup(kind: "approve" | "reject" | "revoke" | "execute", facts: BindingFacts, error: unknown = null) {
  const onConfirm = vi.fn();
  render(<DecisionDialog kind={kind} open onOpenChange={() => {}} facts={facts} pending={false} error={error} onConfirm={onConfirm} />);
  return { onConfirm, user: userEvent.setup() };
}
const confirmBtn = (name: RegExp) => screen.getByRole("button", { name });

describe("DecisionDialog binding facts", () => {
  it.each(["approve", "reject", "revoke", "execute"] as const)("%s restates exactly what is bound", (kind) => {
    setup(kind, base);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByTestId("checksum-full")).toHaveTextContent(CHECKSUM);
    expect(screen.getByTestId("binding-org-id")).toHaveTextContent(base.sfOrgId);
    expect(screen.getByTestId("binding-connection")).toHaveTextContent("Acme UAT");
    expect(screen.getByTestId("binding-deployment-id")).toHaveTextContent(base.deploymentId);
    expect(screen.getByText("Sandbox")).toBeInTheDocument();
  });
});

describe("approve", () => {
  it("non-production: confirm enabled immediately, comments optional", async () => {
    const { onConfirm, user } = setup("approve", base);
    expect(screen.queryByLabelText(/type/i)).toBeNull();
    const btn = confirmBtn(/approve deployment/i);
    expect(btn).toBeEnabled();
    await user.click(btn);
    expect(onConfirm).toHaveBeenCalledWith("");
  });

  it("production: shows the warning and requires typing the org name before confirming", async () => {
    const { onConfirm, user } = setup("approve", prod);
    expect(screen.getByText("Production")).toBeInTheDocument();
    expect(screen.getByText(/targets a PRODUCTION org/i)).toBeInTheDocument();
    const btn = confirmBtn(/approve deployment/i);
    expect(btn).toBeDisabled();
    const input = screen.getByLabelText(/type .*Acme Corporation.* to confirm/i);
    await user.type(input, "Acme Corp");
    expect(btn).toBeDisabled();
    await user.clear(input);
    await user.type(input, "Acme Corporation");
    expect(btn).toBeEnabled();
    await user.click(btn);
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("production falls back to the Salesforce org id when the org name is unknown", () => {
    expect(productionPhrase({ orgName: null, sfOrgId: "00DXYZ" })).toBe("00DXYZ");
    expect(productionPhrase({ orgName: "  ", sfOrgId: "00DXYZ" })).toBe("00DXYZ");
  });
});

describe("reject / revoke", () => {
  it.each([
    ["reject", /reject deployment/i],
    ["revoke", /revoke approval/i],
  ] as const)("%s: submit is disabled until a reason of at least 3 characters is entered", async (kind, name) => {
    const { onConfirm, user } = setup(kind, base);
    const btn = confirmBtn(name);
    expect(btn).toBeDisabled();
    const reason = screen.getByRole("textbox", { name: /reason/i });
    await user.type(reason, "no");
    expect(btn).toBeDisabled();
    await user.type(reason, "pe");
    expect(btn).toBeEnabled();
    await user.click(btn);
    expect(onConfirm).toHaveBeenCalledWith("nope");
  });

  it("whitespace-only reasons do not enable submit", async () => {
    const { user } = setup("reject", base);
    await user.type(screen.getByRole("textbox", { name: /reason/i }), "     ");
    expect(confirmBtn(/reject deployment/i)).toBeDisabled();
  });

  it("production reject does not need the typed confirmation", async () => {
    const { user } = setup("reject", prod);
    expect(screen.queryByLabelText(/to confirm/i)).toBeNull();
    await user.type(screen.getByRole("textbox", { name: /reason/i }), "unsafe");
    expect(confirmBtn(/reject deployment/i)).toBeEnabled();
  });
});

describe("execute", () => {
  it("production requires the typed org name", async () => {
    const { user } = setup("execute", prod);
    const btn = confirmBtn(/execute deployment/i);
    expect(btn).toBeDisabled();
    await user.type(screen.getByLabelText(/to confirm/i), "Acme Corporation");
    expect(btn).toBeEnabled();
  });
  it("non-production executes without typing", () => {
    setup("execute", base);
    expect(confirmBtn(/execute deployment/i)).toBeEnabled();
  });
});

describe("errors", () => {
  it("shows self-approval denial in plain words with the violation code", () => {
    const err = parseApiError(409, { error: { code: "GATE_VIOLATION", message: "Blocked.", details: { violations: [{ code: "SELF_APPROVAL_FORBIDDEN", message: "The requester cannot approve their own deployment." }] }, request_id: "r-1" } });
    setup("approve", base, err);
    expect(screen.getByText("SELF_APPROVAL_FORBIDDEN")).toBeInTheDocument();
    expect(screen.getByText(/requester cannot approve/i)).toBeInTheDocument();
  });
});

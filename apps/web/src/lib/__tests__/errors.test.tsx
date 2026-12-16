import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { ApiError, fieldErrorMap, hintFor, networkError, parseApiError, toApiError } from "@/lib/api/errors";

describe("parseApiError", () => {
  it("parses the standard envelope", () => {
    const e = parseApiError(403, { error: { code: "PERMISSION_DENIED", message: "No.", details: {}, request_id: "req-1" } });
    expect(e).toBeInstanceOf(ApiError);
    expect(e.status).toBe(403);
    expect(e.code).toBe("PERMISSION_DENIED");
    expect(e.message).toBe("No.");
    expect(e.requestId).toBe("req-1");
  });

  it("falls back to the request-id header and a default code for non-conforming bodies", () => {
    const e = parseApiError(502, "<html>bad gateway</html>", "hdr-9");
    expect(e.requestId).toBe("hdr-9");
    expect(e.message).toMatch(/HTTP 502/);
    expect(e.code).toBeTruthy();
  });

  it("understands FastAPI legacy {detail}", () => {
    expect(parseApiError(404, { detail: "Not Found" }).message).toBe("Not Found");
  });

  it("extracts gate violations from 409 GATE_VIOLATION", () => {
    const e = parseApiError(409, {
      error: {
        code: "GATE_VIOLATION",
        message: "Blocked",
        details: { violations: [{ code: "SELF_APPROVAL_FORBIDDEN", message: "Requester cannot approve." }, { code: "PRODUCTION_DISABLED_BY_POLICY", message: "Off." }] },
        request_id: null,
      },
    });
    expect(e.violations.map((v) => v.code)).toEqual(["SELF_APPROVAL_FORBIDDEN", "PRODUCTION_DISABLED_BY_POLICY"]);
  });

  it("extracts 422 field errors (VALIDATION_FAILED and SPEC_INVALID shapes)", () => {
    const a = parseApiError(422, { error: { code: "VALIDATION_FAILED", message: "Invalid", details: { errors: [{ loc: ["body", "email"], message: "bad email", type: "x" }] }, request_id: null } });
    expect(fieldErrorMap(a)).toMatchObject({ email: "bad email" });
    const b = parseApiError(422, { error: { code: "SPEC_INVALID", message: "Invalid", details: { errors: [{ loc: ["topics", 0, "name"], msg: "required" }] }, request_id: null } });
    expect(fieldErrorMap(b)["topics.0.name"]).toBe("required");
  });
});

describe("error coercion", () => {
  it("wraps unknown values", () => {
    expect(toApiError(new Error("boom")).message).toBe("boom");
    expect(toApiError("str").code).toBe("CLIENT_ERROR");
    expect(networkError(new Error("offline")).status).toBe(0);
  });
  it("has a plain-language hint for self-approval denial", () => {
    expect(hintFor("SELF_APPROVAL_FORBIDDEN")).toMatch(/different Owner or Admin/);
  });
});

describe("unreachable API", () => {
  it("explains what an UPSTREAM_UNAVAILABLE / SERVER_ERROR means in plain words", () => {
    expect(hintFor("UPSTREAM_UNAVAILABLE")).toMatch(/cannot reach the AgentForge API/);
    expect(hintFor("SERVER_ERROR")).toMatch(/failed on the server/);
    const e = parseApiError(502, { error: { code: "UPSTREAM_UNAVAILABLE", message: "The AgentForge API is unreachable." } });
    render(<ApiErrorPanel error={e} />);
    expect(screen.getByText(/cannot reach the AgentForge API/)).toBeInTheDocument();
  });
});

describe("ApiErrorPanel", () => {
  it("renders nothing without an error", () => {
    const { container } = render(<ApiErrorPanel error={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("renders gate violations as a checklist with codes, hint and request id", () => {
    const err = parseApiError(409, {
      error: {
        code: "GATE_VIOLATION",
        message: "Execution is blocked.",
        details: { violations: [{ code: "PRODUCTION_CONNECTION_NOT_ENABLED", message: "Connection is not deploy-enabled." }] },
        request_id: "abc-123",
      },
    });
    render(<ApiErrorPanel error={err} title="Could not execute" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Could not execute");
    const list = screen.getByRole("list", { name: /safeguard violations/i });
    expect(within(list).getByText("Connection is not deploy-enabled.")).toBeInTheDocument();
    expect(within(list).getByText("PRODUCTION_CONNECTION_NOT_ENABLED")).toBeInTheDocument();
    expect(screen.getByText(/abc-123/)).toBeInTheDocument();
  });

  it("explains self-approval denial in plain words", () => {
    render(<ApiErrorPanel error={parseApiError(403, { error: { code: "SELF_APPROVAL_FORBIDDEN", message: "Denied.", details: {}, request_id: null } })} />);
    expect(screen.getByText(/you cannot approve it/i)).toBeInTheDocument();
  });

  it("renders server strings as text, never as HTML", () => {
    const err = parseApiError(400, { error: { code: "X", message: "<img src=x onerror=alert(1)>", details: {}, request_id: null } });
    const { container } = render(<ApiErrorPanel error={err} />);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  });
});

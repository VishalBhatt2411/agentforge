import { asArray, asRecord, asString, isRecord, type JsonRecord } from "@/lib/narrow";

export interface GateViolation {
  code: string;
  message: string;
}

export interface FieldError {
  /** Path inside the request body, without the leading "body" segment. */
  loc: string[];
  message: string;
}

/** The normalized error every failed API call is turned into. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: JsonRecord;
  readonly requestId: string | null;
  readonly violations: GateViolation[];
  readonly fieldErrors: FieldError[];

  constructor(init: {
    status: number;
    code: string;
    message: string;
    details?: JsonRecord;
    requestId?: string | null;
  }) {
    super(init.message);
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.details = init.details ?? {};
    this.requestId = init.requestId ?? null;
    this.violations = extractViolations(this.details);
    this.fieldErrors = extractFieldErrors(this.details);
  }

  get isGateViolation(): boolean {
    return this.code === "GATE_VIOLATION" || this.violations.length > 0;
  }

  get isUnauthenticated(): boolean {
    return this.status === 401;
  }

  get isForbidden(): boolean {
    return this.status === 403;
  }
}

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError;
}

function extractViolations(details: JsonRecord): GateViolation[] {
  return asArray(details["violations"]).flatMap((v) => {
    const r = asRecord(v);
    const code = asString(r["code"]);
    const message = asString(r["message"]);
    return code && message ? [{ code, message }] : [];
  });
}

function extractFieldErrors(details: JsonRecord): FieldError[] {
  return asArray(details["errors"]).flatMap((e) => {
    const r = asRecord(e);
    const message = asString(r["message"]) ?? asString(r["msg"]);
    if (!message) return [];
    const loc = asArray(r["loc"]).map((p) => String(p));
    return [{ loc: loc[0] === "body" ? loc.slice(1) : loc, message }];
  });
}

function defaultCode(status: number): string {
  if (status === 401) return "UNAUTHORIZED";
  if (status === 403) return "FORBIDDEN";
  if (status === 404) return "NOT_FOUND";
  if (status === 409) return "CONFLICT";
  if (status === 422) return "VALIDATION_FAILED";
  if (status === 429) return "RATE_LIMITED";
  if (status >= 500) return "SERVER_ERROR";
  return "REQUEST_FAILED";
}

/**
 * Parse an error response body (the API's standard `{ error: { code, message, details, request_id } }`).
 * Tolerates non-conforming bodies (HTML from a proxy, empty bodies, FastAPI's legacy `{detail}`).
 */
export function parseApiError(status: number, body: unknown, headerRequestId?: string | null): ApiError {
  const envelope = isRecord(body) ? asRecord(body["error"]) : {};
  const code = asString(envelope["code"]) ?? defaultCode(status);
  let message = asString(envelope["message"]);
  if (!message && isRecord(body)) {
    const detail = body["detail"];
    message = typeof detail === "string" ? detail : undefined;
  }
  return new ApiError({
    status,
    code,
    message: message ?? `The request failed (HTTP ${status}).`,
    details: asRecord(envelope["details"]),
    requestId: asString(envelope["request_id"]) ?? headerRequestId ?? null,
  });
}

export function networkError(cause: unknown): ApiError {
  return new ApiError({
    status: 0,
    code: "NETWORK_ERROR",
    message:
      cause instanceof Error && cause.message
        ? `Could not reach the server: ${cause.message}`
        : "Could not reach the server. Check your connection and try again.",
  });
}

/** Coerce anything thrown into an ApiError. */
export function toApiError(e: unknown): ApiError {
  if (e instanceof ApiError) return e;
  if (e instanceof Error) return new ApiError({ status: 0, code: "CLIENT_ERROR", message: e.message });
  return new ApiError({ status: 0, code: "CLIENT_ERROR", message: "An unexpected error occurred." });
}

/** Map server field errors to a flat `{ field: message }` object keyed by the last path segment and the full dotted path. */
export function fieldErrorMap(err: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (!(err instanceof ApiError)) return out;
  for (const fe of err.fieldErrors) {
    const full = fe.loc.join(".");
    const last = fe.loc[fe.loc.length - 1];
    if (full && !(full in out)) out[full] = fe.message;
    if (last && !(last in out)) out[last] = fe.message;
  }
  return out;
}

/** Friendly explanations for well-known codes (shown under the server message). */
const HINTS: Record<string, string> = {
  SELF_APPROVAL_FORBIDDEN:
    "You requested this deployment, so you cannot approve it. Ask a different Owner or Admin to review it. Self-approval is never allowed for production.",
  PRODUCTION_DISABLED_BY_POLICY:
    "Production deployments are switched off for this organization. An Owner must enable them in Settings → Tenant policy.",
  PRODUCTION_CONNECTION_NOT_ENABLED:
    "This production connection is not enabled for deployment. An Owner must turn on “Allow deployments” for it.",
  CHECKSUM_CHANGED_AFTER_APPROVAL:
    "The package no longer matches what was approved. The approval is void; create a new deployment and request approval again.",
  PERMISSION_DENIED: "Your role does not allow this action.",
  UPSTREAM_UNAVAILABLE:
    "The web app is running but cannot reach the AgentForge API. Check that the API service is up (and that API_BASE_URL points at it), then retry.",
  SERVER_ERROR: "Something failed on the server. Retry; if it keeps happening, check the server logs and quote the request id if one is shown.",
  STALE_VERSION: "Someone else changed this item. Reload it and re-apply your edit.",
  VERSION_CONFLICT: "Someone else changed this item. Reload it and re-apply your edit.",
  NOT_ALLOWED_IN_PRODUCTION: "This operation is not permitted against production orgs.",
};

export function hintFor(code: string): string | undefined {
  return HINTS[code];
}

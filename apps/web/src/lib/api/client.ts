import createClient, { type Middleware } from "openapi-fetch";
import { getActiveOrgId } from "./org-store";
import { ApiError, networkError, parseApiError } from "./errors";
import type { paths } from "./schema";

/** Routes that must NOT carry a tenant header (they are user-scoped, not tenant-scoped). */
const USER_SCOPED = new Set<string>(["/api/v1/auth/me", "/api/v1/organizations"]);

export const PROXY_BASE = "/api/proxy";
export const CSRF_HEADER = "X-Requested-With";
export const CSRF_VALUE = "agentforge";

export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

const requestHeaders: Middleware = {
  onRequest({ request, schemaPath }) {
    request.headers.set(CSRF_HEADER, CSRF_VALUE);
    const org = getActiveOrgId();
    if (org && !USER_SCOPED.has(schemaPath)) request.headers.set("X-Organization-Id", org);
    if (request.method !== "GET" && request.method !== "HEAD" && !request.headers.has("Idempotency-Key")) {
      request.headers.set("Idempotency-Key", newIdempotencyKey());
    }
    return request;
  },
};

/** Typed client (types generated from openapi.json). The browser only ever talks to the same-origin BFF proxy. */
export const api = createClient<paths>({ baseUrl: PROXY_BASE, credentials: "same-origin" });
api.use(requestHeaders);

interface Result<T> {
  data?: T;
  error?: unknown;
  response: Response;
}

/** Run a typed call; throw a normalized ApiError on any failure (including network errors). */
export async function run<T>(call: Promise<Result<T>>): Promise<T> {
  let r: Result<T>;
  try {
    r = await call;
  } catch (e) {
    throw e instanceof ApiError ? e : networkError(e);
  }
  if (!r.response.ok) throw parseApiError(r.response.status, r.error, r.response.headers.get("x-request-id"));
  if (r.data === undefined) {
    throw new ApiError({ status: r.response.status, code: "EMPTY_RESPONSE", message: "The server returned no data." });
  }
  return r.data;
}

/** Same as {@link run} for endpoints that return 204 No Content. */
export async function runVoid(call: Promise<Result<unknown>>): Promise<void> {
  let r: Result<unknown>;
  try {
    r = await call;
  } catch (e) {
    throw e instanceof ApiError ? e : networkError(e);
  }
  if (!r.response.ok) throw parseApiError(r.response.status, r.error, r.response.headers.get("x-request-id"));
}

/** Raw same-origin fetch through the proxy (multipart upload / binary download — not expressible via openapi-fetch). */
export async function proxyFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set(CSRF_HEADER, CSRF_VALUE);
  const org = getActiveOrgId();
  if (org) headers.set("X-Organization-Id", org);
  const method = (init.method ?? "GET").toUpperCase();
  if (method !== "GET" && !headers.has("Idempotency-Key")) headers.set("Idempotency-Key", newIdempotencyKey());
  try {
    return await fetch(`${PROXY_BASE}${path}`, { ...init, headers, credentials: "same-origin" });
  } catch (e) {
    throw networkError(e);
  }
}

export async function assertOk(res: Response): Promise<Response> {
  if (res.ok) return res;
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  throw parseApiError(res.status, body, res.headers.get("x-request-id"));
}

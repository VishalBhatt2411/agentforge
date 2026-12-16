/**
 * Pure helpers for the BFF proxy route (`src/app/api/proxy/[...path]/route.ts`).
 * Kept framework-free so the security-relevant behaviour (header allow-list, CSRF, path hygiene) is unit-tested.
 */

/** The ONLY request headers forwarded to the API. Everything else (cookies, host, origin, referer…) is dropped. */
export const FORWARDED_REQUEST_HEADERS = ["x-organization-id", "idempotency-key", "content-type"] as const;

/** The only response headers returned to the browser. */
export const FORWARDED_RESPONSE_HEADERS = ["content-type", "content-disposition", "content-length", "x-request-id", "retry-after"] as const;

export const CSRF_HEADER_NAME = "x-requested-with";
export const CSRF_HEADER_VALUE = "agentforge";

export const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);
export const ALLOWED_METHODS = new Set(["GET", "POST", "PUT", "PATCH", "DELETE"]);

export function filterRequestHeaders(incoming: Headers, token: string): Headers {
  const out = new Headers();
  for (const name of FORWARDED_REQUEST_HEADERS) {
    const v = incoming.get(name);
    if (v) out.set(name, v);
  }
  out.set("authorization", `Bearer ${token}`);
  return out;
}

export function filterResponseHeaders(upstream: Headers): Headers {
  const out = new Headers();
  for (const name of FORWARDED_RESPONSE_HEADERS) {
    const v = upstream.get(name);
    if (v) out.set(name, v);
  }
  out.set("cache-control", "no-store");
  out.set("x-content-type-options", "nosniff");
  return out;
}

/** Origin this app is served from, as the browser sees it (honours reverse-proxy headers and APP_ORIGIN). */
export function expectedOrigin(headers: Headers, requestUrl: string, appOrigin?: string | undefined): string {
  if (appOrigin) return appOrigin.replace(/\/+$/, "");
  const host = headers.get("x-forwarded-host") ?? headers.get("host") ?? new URL(requestUrl).host;
  const proto = headers.get("x-forwarded-proto") ?? new URL(requestUrl).protocol.replace(":", "");
  return `${proto.split(",")[0]?.trim()}://${host.split(",")[0]?.trim()}`;
}

export type CsrfResult = { ok: true } | { ok: false; reason: string };

/**
 * CSRF defence for state-changing requests: the custom header cannot be sent cross-site without a CORS preflight
 * (which this app never allows), AND the Origin header must equal our own origin.
 */
export function checkCsrf(method: string, headers: Headers, requestUrl: string, appOrigin?: string | undefined): CsrfResult {
  if (SAFE_METHODS.has(method.toUpperCase())) return { ok: true };
  if (headers.get(CSRF_HEADER_NAME) !== CSRF_HEADER_VALUE) {
    return { ok: false, reason: "Missing or invalid X-Requested-With header." };
  }
  const origin = headers.get("origin");
  if (!origin) return { ok: false, reason: "Missing Origin header." };
  if (origin !== expectedOrigin(headers, requestUrl, appOrigin)) {
    return { ok: false, reason: "Cross-origin request rejected." };
  }
  return { ok: true };
}

/**
 * Build the upstream URL for `/api/proxy/<segments>`. Accepts `clients/…` as well as `api/v1/clients/…`
 * (the generated client uses the OpenAPI paths, which already include `/api/v1`).
 * Returns null for anything that could escape `/api/v1` (dot segments, encoded slashes, backslashes, empty).
 */
export function buildUpstreamUrl(apiBase: string, segments: string[], search: string): URL | null {
  let parts = segments.slice();
  if (parts[0] === "api" && parts[1] === "v1") parts = parts.slice(2);
  if (parts.length === 0) return null;
  for (const raw of parts) {
    let seg: string;
    try {
      seg = decodeURIComponent(raw);
    } catch {
      return null;
    }
    if (seg === "" || seg === "." || seg === ".." || seg.includes("/") || seg.includes("\\") || seg.includes("\0")) return null;
  }
  const base = new URL(apiBase);
  const url = new URL(`${base.origin}${base.pathname.replace(/\/+$/, "")}/api/v1/${parts.map(encodeURIComponent).join("/")}`);
  url.search = search;
  if (url.origin !== base.origin) return null;
  return url;
}

export function jsonError(status: number, code: string, message: string, extraHeaders?: HeadersInit): Response {
  return new Response(JSON.stringify({ error: { code, message, details: {}, request_id: null } }), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", ...(extraHeaders ?? {}) },
  });
}

import { getCookie } from "@/lib/auth/http";
import { sessionCookieName } from "@/lib/auth/cookies";
import {
  ALLOWED_METHODS,
  SAFE_METHODS,
  buildUpstreamUrl,
  checkCsrf,
  filterRequestHeaders,
  filterResponseHeaders,
  jsonError,
} from "@/lib/proxy";

export interface ProxyEnv {
  API_BASE_URL?: string | undefined;
  APP_ORIGIN?: string | undefined;
  NODE_ENV?: string | undefined;
}

const UPSTREAM_TIMEOUT_MS = 120_000;

/**
 * Backend-for-frontend proxy: the browser never sees the access token. The token comes from the httpOnly session cookie
 * and is attached server-side; headers are allow-listed in both directions; state-changing calls need CSRF proof.
 */
export async function handleProxy(
  req: Request,
  segments: string[],
  env: ProxyEnv,
  fetchImpl: typeof fetch = fetch,
): Promise<Response> {
  const method = req.method.toUpperCase();
  if (!ALLOWED_METHODS.has(method)) return jsonError(405, "METHOD_NOT_ALLOWED", "Method not allowed.");

  const csrf = checkCsrf(method, req.headers, req.url, env.APP_ORIGIN);
  if (!csrf.ok) return jsonError(403, "CSRF_REJECTED", csrf.reason);

  const token = getCookie(req.headers.get("cookie"), sessionCookieName(env));
  if (!token) return jsonError(401, "UNAUTHORIZED", "You are not signed in.");

  if (!env.API_BASE_URL) return jsonError(500, "PROXY_MISCONFIGURED", "API_BASE_URL is not configured.");
  const upstream = buildUpstreamUrl(env.API_BASE_URL, segments, new URL(req.url).search);
  if (!upstream) return jsonError(400, "BAD_PATH", "Invalid API path.");

  const init: RequestInit = {
    method,
    headers: filterRequestHeaders(req.headers, token),
    redirect: "manual",
    cache: "no-store",
    signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
  };
  if (!SAFE_METHODS.has(method)) init.body = await req.arrayBuffer();

  let res: Response;
  try {
    res = await fetchImpl(upstream, init);
  } catch {
    return jsonError(502, "UPSTREAM_UNAVAILABLE", "The AgentForge API is unreachable.");
  }
  // Stream the body through (binary package ZIPs included) — no buffering, no header leakage.
  return new Response(res.status === 204 || res.status === 304 ? null : res.body, {
    status: res.status,
    headers: filterResponseHeaders(res.headers),
  });
}

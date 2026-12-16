import { checkCsrf, jsonError } from "@/lib/proxy";
import { OIDC_FLOW_COOKIE, isProduction, sessionCookieName, sessionCookieOptions } from "./cookies";
import { DEV_TOKEN_TTL_SECONDS, devLoginAllowed, devLoginSchema, mintDevToken, type DevLoginEnv } from "./devToken";
import { expiredCookie, getCookie, json, redirect, serializeCookie } from "./http";
import { buildAuthorizeUrl, discover, exchangeCode, oidcConfig, parseFlowCookie, type OidcEnv } from "./oidc";
import { codeChallengeS256, generateCodeVerifier, generateState, safeEqual, safeNextPath } from "./pkce";

export type AuthEnv = DevLoginEnv & OidcEnv & { APP_ORIGIN?: string | undefined };

/** POST /api/dev-login — local development only. Refused in production builds or unless ENABLE_DEV_LOGIN=true. */
export async function handleDevLogin(req: Request, env: AuthEnv): Promise<Response> {
  if (!devLoginAllowed(env)) {
    return jsonError(404, "NOT_FOUND", "Not found."); // do not reveal the route exists
  }
  const csrf = checkCsrf(req.method, req.headers, req.url, env.APP_ORIGIN);
  if (!csrf.ok) return jsonError(403, "CSRF_REJECTED", csrf.reason);
  if (req.method !== "POST") return jsonError(405, "METHOD_NOT_ALLOWED", "Use POST.");
  let body: unknown;
  try {
    body = await req.json();
  } catch {
    return jsonError(400, "BAD_REQUEST", "Expected a JSON body.");
  }
  const parsed = devLoginSchema.safeParse(body);
  if (!parsed.success) {
    return json(
      {
        error: {
          code: "VALIDATION_FAILED",
          message: "The request is invalid.",
          details: { errors: parsed.error.issues.map((i) => ({ loc: i.path.map(String), message: i.message })) },
          request_id: null,
        },
      },
      { status: 422 },
    );
  }
  let token: string;
  try {
    token = await mintDevToken(parsed.data, env);
  } catch (e) {
    return jsonError(500, "DEV_LOGIN_MISCONFIGURED", e instanceof Error ? e.message : "Dev login is misconfigured.");
  }
  const cookie = serializeCookie(sessionCookieName(env), token, sessionCookieOptions(DEV_TOKEN_TTL_SECONDS, env));
  return json({ ok: true }, { cookies: [cookie] });
}

/** POST /api/auth/logout — clears the session cookie. */
export function handleLogout(req: Request, env: AuthEnv): Response {
  const csrf = checkCsrf(req.method, req.headers, req.url, env.APP_ORIGIN);
  if (!csrf.ok) return jsonError(403, "CSRF_REJECTED", csrf.reason);
  const secure = isProduction(env);
  return json({ ok: true }, { cookies: [expiredCookie(sessionCookieName(env), secure), expiredCookie(OIDC_FLOW_COOKIE, secure)] });
}

/** GET /api/auth/login — start the OIDC authorization-code + PKCE flow. (UNVERIFIED against a live IdP.) */
export async function handleOidcLogin(req: Request, env: AuthEnv, fetchImpl: typeof fetch = fetch): Promise<Response> {
  const cfg = oidcConfig(env);
  if (!cfg) return jsonError(404, "NOT_FOUND", "OIDC is not configured.");
  const next = safeNextPath(new URL(req.url).searchParams.get("next"));
  try {
    const endpoints = await discover(cfg, fetchImpl);
    const state = generateState();
    const verifier = generateCodeVerifier();
    const url = buildAuthorizeUrl(cfg, endpoints, { state, codeChallenge: await codeChallengeS256(verifier) });
    const flow = serializeCookie(OIDC_FLOW_COOKIE, JSON.stringify({ state, verifier, next }), {
      httpOnly: true,
      sameSite: "lax", // must survive the top-level redirect back from the IdP
      secure: isProduction(env),
      path: "/",
      maxAge: 600,
    });
    return redirect(url, [flow], 302);
  } catch {
    return redirect("/login?error=oidc_unavailable", [], 302);
  }
}

/** GET /api/auth/callback — validate state, exchange the code (PKCE), set the session cookie. */
export async function handleOidcCallback(req: Request, env: AuthEnv, fetchImpl: typeof fetch = fetch): Promise<Response> {
  const cfg = oidcConfig(env);
  if (!cfg) return jsonError(404, "NOT_FOUND", "OIDC is not configured.");
  const secure = isProduction(env);
  const clearFlow = expiredCookie(OIDC_FLOW_COOKIE, secure);
  const url = new URL(req.url);
  const flow = parseFlowCookie(getCookie(req.headers.get("cookie"), OIDC_FLOW_COOKIE));
  const state = url.searchParams.get("state");
  const code = url.searchParams.get("code");
  if (url.searchParams.get("error") || !flow || !state || !code || !safeEqual(flow.state, state)) {
    return redirect("/login?error=oidc_failed", [clearFlow], 302);
  }
  try {
    const endpoints = await discover(cfg, fetchImpl);
    const { accessToken, expiresIn } = await exchangeCode(cfg, endpoints, { code, codeVerifier: flow.verifier }, fetchImpl);
    const session = serializeCookie(sessionCookieName(env), accessToken, sessionCookieOptions(expiresIn, env));
    return redirect(safeNextPath(flow.next), [session, clearFlow], 302);
  } catch {
    return redirect("/login?error=oidc_failed", [clearFlow], 302);
  }
}

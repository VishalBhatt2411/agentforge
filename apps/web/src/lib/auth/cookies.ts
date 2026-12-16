/** Session cookie naming/options. The access token lives ONLY in this httpOnly cookie — never in JS-readable storage. */
export const SESSION_COOKIE_DEV = "af_session";
export const SESSION_COOKIE_PROD = "__Host-af_session";
export const OIDC_FLOW_COOKIE = "af_oidc_flow";
export const THEME_COOKIE = "af_theme";

export function isProduction(env: { NODE_ENV?: string | undefined } = process.env): boolean {
  return env.NODE_ENV === "production";
}

export function sessionCookieName(env: { NODE_ENV?: string | undefined } = process.env): string {
  return isProduction(env) ? SESSION_COOKIE_PROD : SESSION_COOKIE_DEV;
}

/** Names accepted when *reading* (middleware) so a dev cookie never authenticates a production build and vice versa. */
export function acceptedSessionCookieNames(env: { NODE_ENV?: string | undefined } = process.env): string[] {
  return [sessionCookieName(env)];
}

export interface CookieOptions {
  httpOnly: true;
  sameSite: "lax";
  secure: boolean;
  path: "/";
  maxAge: number;
}

export const MAX_SESSION_SECONDS = 60 * 60;

export function sessionCookieOptions(
  maxAgeSeconds: number,
  env: { NODE_ENV?: string | undefined } = process.env,
): CookieOptions {
  return {
    httpOnly: true,
    sameSite: "lax",
    secure: isProduction(env),
    path: "/",
    maxAge: Math.max(60, Math.min(Math.floor(maxAgeSeconds), MAX_SESSION_SECONDS)),
  };
}

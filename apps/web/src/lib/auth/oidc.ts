/**
 * OIDC authorization-code + PKCE, hand-rolled server-side (route handlers drive it).
 *
 * UNVERIFIED against a live IdP: written against RFC 6749/7636 and OIDC Discovery; the unit tests cover the
 * pure parts (authorize URL, config parsing, PKCE/state). Known limitations: no refresh-token rotation (the session
 * ends when the access token expires and the user signs in again), and the ID token is not used or validated here —
 * the API validates the bearer access token (issuer/audience/JWKS) on every request.
 */
import { z } from "zod";

export interface OidcEnv {
  OIDC_ISSUER?: string | undefined;
  OIDC_CLIENT_ID?: string | undefined;
  OIDC_REDIRECT_URI?: string | undefined;
  OIDC_CLIENT_SECRET?: string | undefined;
  OIDC_SCOPES?: string | undefined;
  OIDC_AUDIENCE?: string | undefined;
}

export interface OidcConfig {
  issuer: string;
  clientId: string;
  redirectUri: string;
  clientSecret?: string;
  scopes: string;
  audience?: string;
}

export function oidcConfig(env: OidcEnv): OidcConfig | null {
  if (!env.OIDC_ISSUER || !env.OIDC_CLIENT_ID || !env.OIDC_REDIRECT_URI) return null;
  return {
    issuer: env.OIDC_ISSUER.replace(/\/+$/, ""),
    clientId: env.OIDC_CLIENT_ID,
    redirectUri: env.OIDC_REDIRECT_URI,
    scopes: env.OIDC_SCOPES?.trim() || "openid profile email",
    ...(env.OIDC_CLIENT_SECRET ? { clientSecret: env.OIDC_CLIENT_SECRET } : {}),
    ...(env.OIDC_AUDIENCE ? { audience: env.OIDC_AUDIENCE } : {}),
  };
}

const discoverySchema = z.object({
  authorization_endpoint: z.url(),
  token_endpoint: z.url(),
  end_session_endpoint: z.url().optional(),
});
export type OidcEndpoints = z.infer<typeof discoverySchema>;

const discoveryCache = new Map<string, { at: number; value: OidcEndpoints }>();

export async function discover(cfg: OidcConfig, fetchImpl: typeof fetch = fetch): Promise<OidcEndpoints> {
  const hit = discoveryCache.get(cfg.issuer);
  if (hit && Date.now() - hit.at < 10 * 60_000) return hit.value;
  const res = await fetchImpl(`${cfg.issuer}/.well-known/openid-configuration`, { cache: "no-store" });
  if (!res.ok) throw new Error(`OIDC discovery failed (HTTP ${res.status}).`);
  const value = discoverySchema.parse(await res.json());
  discoveryCache.set(cfg.issuer, { at: Date.now(), value });
  return value;
}

export function buildAuthorizeUrl(
  cfg: OidcConfig,
  endpoints: Pick<OidcEndpoints, "authorization_endpoint">,
  params: { state: string; codeChallenge: string },
): string {
  const u = new URL(endpoints.authorization_endpoint);
  u.searchParams.set("response_type", "code");
  u.searchParams.set("client_id", cfg.clientId);
  u.searchParams.set("redirect_uri", cfg.redirectUri);
  u.searchParams.set("scope", cfg.scopes);
  u.searchParams.set("state", params.state);
  u.searchParams.set("code_challenge", params.codeChallenge);
  u.searchParams.set("code_challenge_method", "S256");
  if (cfg.audience) u.searchParams.set("audience", cfg.audience);
  return u.toString();
}

const tokenSchema = z.object({
  access_token: z.string().min(10),
  token_type: z.string(),
  expires_in: z.number().positive().optional(),
});

export async function exchangeCode(
  cfg: OidcConfig,
  endpoints: Pick<OidcEndpoints, "token_endpoint">,
  params: { code: string; codeVerifier: string },
  fetchImpl: typeof fetch = fetch,
): Promise<{ accessToken: string; expiresIn: number }> {
  const body = new URLSearchParams({
    grant_type: "authorization_code",
    code: params.code,
    redirect_uri: cfg.redirectUri,
    client_id: cfg.clientId,
    code_verifier: params.codeVerifier,
  });
  if (cfg.clientSecret) body.set("client_secret", cfg.clientSecret);
  const res = await fetchImpl(endpoints.token_endpoint, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded", accept: "application/json" },
    body,
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`Token exchange failed (HTTP ${res.status}).`); // never include the body: may echo secrets
  const parsed = tokenSchema.parse(await res.json());
  return { accessToken: parsed.access_token, expiresIn: parsed.expires_in ?? 3600 };
}

/** Short-lived, httpOnly flow cookie carrying the PKCE verifier + state between /login and /callback. */
export const flowSchema = z.object({ state: z.string().min(16), verifier: z.string().min(43), next: z.string() });
export type OidcFlow = z.infer<typeof flowSchema>;

export function parseFlowCookie(raw: string | undefined): OidcFlow | null {
  if (!raw) return null;
  try {
    const parsed = flowSchema.safeParse(JSON.parse(raw));
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}

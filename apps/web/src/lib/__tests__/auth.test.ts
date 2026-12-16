// @vitest-environment node
import { decodeJwt } from "jose";
import { describe, expect, it } from "vitest";
import { handleDevLogin, handleLogout } from "@/lib/auth/handlers";
import { mintDevToken } from "@/lib/auth/devToken";
import { buildAuthorizeUrl, oidcConfig, parseFlowCookie } from "@/lib/auth/oidc";
import { codeChallengeS256, generateCodeVerifier, generateState, safeEqual, safeNextPath } from "@/lib/auth/pkce";

const SECRET = "x".repeat(32);
const csrf = { "x-requested-with": "agentforge", origin: "http://app.test", "content-type": "application/json" };
const login = (env: object) =>
  handleDevLogin(new Request("http://app.test/api/dev-login", { method: "POST", headers: csrf, body: JSON.stringify({ email: "Dev@Example.com", name: "Dev" }) }), { APP_ORIGIN: "http://app.test", DEV_AUTH_SECRET: SECRET, ...env });

describe("dev login", () => {
  it("is refused (404) in production even when ENABLE_DEV_LOGIN=true", async () => {
    const res = await login({ NODE_ENV: "production", ENABLE_DEV_LOGIN: "true" });
    expect(res.status).toBe(404);
    expect(res.headers.get("set-cookie")).toBeNull();
  });
  it("is refused unless explicitly enabled", async () => {
    expect((await login({ NODE_ENV: "development" })).status).toBe(404);
  });
  it("issues an httpOnly SameSite=Lax session cookie in development", async () => {
    const res = await login({ NODE_ENV: "development", ENABLE_DEV_LOGIN: "true" });
    expect(res.status).toBe(200);
    const c = res.headers.get("set-cookie") ?? "";
    expect(c).toMatch(/^af_session=/);
    expect(c).toMatch(/HttpOnly/i);
    expect(c).toMatch(/SameSite=Lax/i);
    expect(await res.text()).not.toContain("af_session=");
  });
  it("rejects cross-origin / missing-CSRF requests", async () => {
    const res = await handleDevLogin(new Request("http://app.test/api/dev-login", { method: "POST", headers: { "content-type": "application/json", origin: "http://evil.test" }, body: "{}" }), { APP_ORIGIN: "http://app.test", NODE_ENV: "development", ENABLE_DEV_LOGIN: "true", DEV_AUTH_SECRET: SECRET });
    expect(res.status).toBe(403);
  });
  it("returns 422 field errors for an invalid email", async () => {
    const res = await handleDevLogin(new Request("http://app.test/api/dev-login", { method: "POST", headers: csrf, body: JSON.stringify({ email: "nope", name: "" }) }), { APP_ORIGIN: "http://app.test", NODE_ENV: "development", ENABLE_DEV_LOGIN: "true", DEV_AUTH_SECRET: SECRET });
    expect(res.status).toBe(422);
  });
  it("logout clears the cookie", () => {
    const res = handleLogout(new Request("http://app.test/api/auth/logout", { method: "POST", headers: csrf }), { APP_ORIGIN: "http://app.test", NODE_ENV: "development" });
    expect(res.headers.get("set-cookie")).toMatch(/Max-Age=0|Expires=/i);
  });
});

describe("mintDevToken", () => {
  it("includes the claims the API requires, including email_verified === true", async () => {
    const token = await mintDevToken({ email: "dev@example.com", name: "Dev" }, { DEV_AUTH_SECRET: SECRET }, 1_000_000);
    const claims = decodeJwt(token);
    expect(claims.sub).toBe("dev|dev@example.com");
    expect(claims["email"]).toBe("dev@example.com");
    expect(claims["email_verified"]).toBe(true);
    expect(claims["name"]).toBe("Dev");
    expect(claims.iss).toBe("agentforge-dev");
    expect(claims.iat).toBe(1_000_000);
    expect(claims.exp).toBe(1_000_000 + 3600);
  });
  it("refuses a missing or short secret", async () => {
    await expect(mintDevToken({ email: "a@b.co", name: "A" }, {})).rejects.toThrow(/DEV_AUTH_SECRET/);
    await expect(mintDevToken({ email: "a@b.co", name: "A" }, { DEV_AUTH_SECRET: "short" })).rejects.toThrow();
  });
});

describe("PKCE / state", () => {
  it("matches the RFC 7636 appendix B test vector", async () => {
    expect(await codeChallengeS256("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")).toBe("E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM");
  });
  it("generates URL-safe, long, unique verifiers and states", () => {
    const v = generateCodeVerifier();
    expect(v).toMatch(/^[A-Za-z0-9_-]{43,128}$/);
    expect(generateCodeVerifier()).not.toBe(v);
    expect(generateState()).toMatch(/^[A-Za-z0-9_-]{16,}$/);
  });
  it("compares in a length-safe way", () => {
    expect(safeEqual("abc", "abc")).toBe(true);
    expect(safeEqual("abc", "abd")).toBe(false);
    expect(safeEqual("abc", "abcd")).toBe(false);
  });
  it("only allows same-origin relative return paths", () => {
    expect(safeNextPath("/projects/1?tab=spec")).toBe("/projects/1?tab=spec");
    for (const bad of ["//evil.test", "https://evil.test", "/\\evil.test", "javascript:alert(1)", "", null, undefined]) expect(safeNextPath(bad as string | null | undefined), String(bad)).toBe("/");
  });
});

describe("OIDC helpers (UNVERIFIED against a live IdP)", () => {
  const cfg = oidcConfig({ OIDC_ISSUER: "https://idp.example", OIDC_CLIENT_ID: "cid", OIDC_REDIRECT_URI: "http://app.test/api/auth/callback" } as never);
  it("builds an authorization-code + PKCE S256 URL", () => {
    if (!cfg) throw new Error("expected OIDC config");
    const url = new URL(buildAuthorizeUrl(cfg, { authorization_endpoint: "https://idp.example/authorize" } as never, { state: "s".repeat(24), challenge: "chal" } as never));
    expect(url.searchParams.get("response_type")).toBe("code");
    expect(url.searchParams.get("code_challenge_method")).toBe("S256");
    expect(url.searchParams.get("client_id")).toBe("cid");
  });
  it("rejects malformed flow cookies", () => {
    expect(parseFlowCookie(undefined)).toBeNull();
    expect(parseFlowCookie("not-json")).toBeNull();
    expect(parseFlowCookie(JSON.stringify({ state: "short" }))).toBeNull();
  });
});

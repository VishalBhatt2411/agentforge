// @vitest-environment node
import { describe, expect, it, vi } from "vitest";
import { buildUpstreamUrl, checkCsrf, filterRequestHeaders, filterResponseHeaders } from "@/lib/proxy";
import { handleProxy } from "@/lib/proxy-handler";

const ENV = { API_BASE_URL: "http://api.test:8000", APP_ORIGIN: "http://app.test", NODE_ENV: "development" };

function req(method: string, path: string, headers: Record<string, string> = {}, body?: string): Request {
  return new Request(`http://app.test/api/proxy/${path}`, { method, headers, ...(body !== undefined ? { body } : {}) });
}
const csrf = { "x-requested-with": "agentforge", origin: "http://app.test" };
const cookie = { cookie: "af_session=TOKEN123" };

describe("header allow-listing", () => {
  it("forwards only allow-listed request headers and injects the bearer token", () => {
    const h = new Headers({ "x-organization-id": "o1", "idempotency-key": "k", "content-type": "application/json", cookie: "af_session=T", authorization: "Bearer evil", "x-forwarded-for": "1.2.3.4", "x-custom": "z", origin: "http://app.test" });
    const out = filterRequestHeaders(h, "REAL");
    expect(out.get("authorization")).toBe("Bearer REAL");
    expect(out.get("x-organization-id")).toBe("o1");
    expect(out.get("idempotency-key")).toBe("k");
    expect(out.get("content-type")).toBe("application/json");
    expect(out.get("cookie")).toBeNull();
    expect(out.get("x-forwarded-for")).toBeNull();
    expect(out.get("x-custom")).toBeNull();
    expect(out.get("origin")).toBeNull();
  });
  it("forwards only allow-listed response headers", () => {
    const out = filterResponseHeaders(new Headers({ "content-type": "application/json", "x-request-id": "r", "set-cookie": "x=1", server: "uvicorn", "x-powered-by": "py" }));
    expect(out.get("x-request-id")).toBe("r");
    expect(out.get("set-cookie")).toBeNull();
    expect(out.get("server")).toBeNull();
    expect(out.get("x-powered-by")).toBeNull();
    expect(out.get("cache-control")).toBe("no-store");
  });
});

describe("CSRF / origin check", () => {
  it("allows safe methods without proof", () => {
    expect(checkCsrf("GET", new Headers(), "http://app.test/x", "http://app.test").ok).toBe(true);
  });
  it("rejects missing custom header, missing origin and cross-origin", () => {
    expect(checkCsrf("POST", new Headers({ origin: "http://app.test" }), "http://app.test/x", "http://app.test").ok).toBe(false);
    expect(checkCsrf("POST", new Headers({ "x-requested-with": "agentforge" }), "http://app.test/x", "http://app.test").ok).toBe(false);
    expect(checkCsrf("POST", new Headers({ "x-requested-with": "agentforge", origin: "http://evil.test" }), "http://app.test/x", "http://app.test").ok).toBe(false);
  });
  it("accepts matching origin + header, honouring x-forwarded-* when APP_ORIGIN is unset", () => {
    expect(checkCsrf("DELETE", new Headers(csrf), "http://app.test/x", "http://app.test").ok).toBe(true);
    const h = new Headers({ "x-requested-with": "agentforge", origin: "https://portal.example", "x-forwarded-host": "portal.example", "x-forwarded-proto": "https" });
    expect(checkCsrf("POST", h, "http://internal:3000/x").ok).toBe(true);
  });
});

describe("upstream path hygiene", () => {
  it("builds /api/v1 URLs and accepts an api/v1 prefix", () => {
    expect(buildUpstreamUrl("http://api.test:8000", ["clients"], "?limit=5")?.toString()).toBe("http://api.test:8000/api/v1/clients?limit=5");
    expect(buildUpstreamUrl("http://api.test:8000", ["api", "v1", "clients"], "")?.pathname).toBe("/api/v1/clients");
  });
  it("rejects traversal and smuggling", () => {
    for (const seg of [["..", "admin"], [".", "x"], ["a%2Fb"], ["a\\b"], [""], ["a/b"]]) expect(buildUpstreamUrl("http://api.test", seg, ""), JSON.stringify(seg)).toBeNull();
  });
});

describe("handleProxy", () => {
  const ok = () => vi.fn(async () => new Response(JSON.stringify({ ok: true }), { status: 200, headers: { "content-type": "application/json", "set-cookie": "leak=1", "x-request-id": "rid" } }));

  it("401s without a session cookie and never calls upstream", async () => {
    const f = ok();
    const res = await handleProxy(req("GET", "clients"), ["clients"], ENV, f);
    expect(res.status).toBe(401);
    expect(f).not.toHaveBeenCalled();
  });
  it("403s state-changing requests without CSRF proof", async () => {
    const f = ok();
    const res = await handleProxy(req("POST", "clients", { ...cookie, "content-type": "application/json" }, "{}"), ["clients"], ENV, f);
    expect(res.status).toBe(403);
    expect(f).not.toHaveBeenCalled();
  });
  it("403s cross-origin POSTs", async () => {
    const f = ok();
    const res = await handleProxy(req("POST", "clients", { ...cookie, "x-requested-with": "agentforge", origin: "http://evil.test" }, "{}"), ["clients"], ENV, f);
    expect(res.status).toBe(403);
  });
  it("forwards with bearer token and allow-listed headers only; strips upstream set-cookie", async () => {
    const f = ok();
    const res = await handleProxy(req("POST", "clients", { ...cookie, ...csrf, "x-organization-id": "org-1", "idempotency-key": "idem", "content-type": "application/json", "x-evil": "1" }, '{"a":1}'), ["clients"], ENV, f);
    expect(res.status).toBe(200);
    expect(res.headers.get("set-cookie")).toBeNull();
    expect(res.headers.get("x-request-id")).toBe("rid");
    const [url, init] = f.mock.calls[0] as unknown as [URL, RequestInit];
    expect(url.toString()).toBe("http://api.test:8000/api/v1/clients");
    const sent = new Headers(init.headers);
    expect(sent.get("authorization")).toBe("Bearer TOKEN123");
    expect(sent.get("x-organization-id")).toBe("org-1");
    expect(sent.get("idempotency-key")).toBe("idem");
    expect(sent.get("x-evil")).toBeNull();
    expect(sent.get("cookie")).toBeNull();
  });
  it("400s unsafe paths and 405s unsupported methods", async () => {
    const f = ok();
    expect((await handleProxy(req("GET", "x", cookie), ["..", "x"], ENV, f)).status).toBe(400);
    expect((await handleProxy(req("OPTIONS", "x", cookie), ["x"], ENV, f)).status).toBe(405);
    expect(f).not.toHaveBeenCalled();
  });
  it("502s when the API is unreachable without leaking details", async () => {
    const res = await handleProxy(req("GET", "clients", cookie), ["clients"], ENV, vi.fn(async () => { throw new Error("ECONNREFUSED 10.0.0.5"); }));
    expect(res.status).toBe(502);
    expect(await res.text()).not.toContain("10.0.0.5");
  });
});

import { SignJWT } from "jose";
import { z } from "zod";

export interface DevLoginEnv {
  NODE_ENV?: string | undefined;
  ENABLE_DEV_LOGIN?: string | undefined;
  DEV_AUTH_SECRET?: string | undefined;
  DEV_AUTH_ISSUER?: string | undefined;
}

export const devLoginSchema = z.object({
  email: z.string().trim().toLowerCase().pipe(z.email().max(254)),
  name: z.string().trim().min(1).max(120),
});
export type DevLoginInput = z.infer<typeof devLoginSchema>;

/** Dev login is hard-disabled in production builds regardless of ENABLE_DEV_LOGIN. */
export function devLoginAllowed(env: DevLoginEnv): boolean {
  return env.NODE_ENV !== "production" && env.ENABLE_DEV_LOGIN === "true";
}

export const DEV_TOKEN_TTL_SECONDS = 3600;

/**
 * Mint an HS256 token the API's DevVerifier accepts (ENVIRONMENT=local, DEV_AUTH_ENABLED=true).
 * Runs on the server only; the secret is a server env var (never NEXT_PUBLIC_).
 */
export async function mintDevToken(input: DevLoginInput, env: DevLoginEnv, nowSeconds = Math.floor(Date.now() / 1000)): Promise<string> {
  const secret = env.DEV_AUTH_SECRET;
  if (!secret || secret.length < 16) throw new Error("DEV_AUTH_SECRET is not configured (min 16 chars).");
  return new SignJWT({ email: input.email, email_verified: true, name: input.name })
    .setProtectedHeader({ alg: "HS256", typ: "JWT" })
    .setSubject(`dev|${input.email}`)
    .setIssuer(env.DEV_AUTH_ISSUER || "agentforge-dev")
    .setIssuedAt(nowSeconds)
    .setExpirationTime(nowSeconds + DEV_TOKEN_TTL_SECONDS)
    .sign(new TextEncoder().encode(secret));
}

import { devLoginAllowed, type DevLoginEnv } from "./devToken";
import { oidcConfig, type OidcEnv } from "./oidc";

/** Which sign-in methods are available in this deployment. Both live behind the same httpOnly-cookie session. */
export interface AuthProvider {
  id: "dev" | "oidc";
  label: string;
  /** Where the login page sends the user (or the endpoint the form posts to). */
  startPath: string;
}

export function availableProviders(env: DevLoginEnv & OidcEnv): AuthProvider[] {
  const out: AuthProvider[] = [];
  if (oidcConfig(env)) out.push({ id: "oidc", label: "Single sign-on (OIDC)", startPath: "/api/auth/login" });
  if (devLoginAllowed(env)) out.push({ id: "dev", label: "Local development sign-in", startPath: "/api/dev-login" });
  return out;
}

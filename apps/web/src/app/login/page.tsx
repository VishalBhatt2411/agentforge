import type { Metadata } from "next";
import { availableProviders } from "@/lib/auth/provider";
import { safeNextPath } from "@/lib/auth/pkce";
import { LoginForm } from "./login-form";

export const metadata: Metadata = { title: "Sign in" };
export const dynamic = "force-dynamic";

const ERRORS: Record<string, string> = {
  oidc_failed: "Single sign-on failed. Please try again.",
  oidc_unavailable: "The identity provider is unavailable right now.",
};

export default async function LoginPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const sp = await searchParams;
  const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);
  const providers = availableProviders(process.env);
  const next = safeNextPath(one(sp["next"]));
  const errKey = one(sp["error"]);
  const notice = one(sp["expired"]) ? "Your session has expired. Please sign in again." : undefined;

  return (
    <main id="main" tabIndex={-1} className="flex min-h-screen items-center justify-center p-4">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center">
          <div aria-hidden className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-accent text-xl font-bold text-accent-ink">
            A
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">Sign in to {process.env["NEXT_PUBLIC_APP_NAME"] ?? "AgentForge"}</h1>
          <p className="mt-1 text-sm text-muted">The Agentforce Implementation Factory</p>
        </div>
        <LoginForm
          next={next}
          hasOidc={providers.some((p) => p.id === "oidc")}
          hasDev={providers.some((p) => p.id === "dev")}
          {...(errKey ? { errorMessage: ERRORS[errKey] ?? "Sign-in failed." } : {})}
          {...(notice ? { notice } : {})}
        />
      </div>
    </main>
  );
}

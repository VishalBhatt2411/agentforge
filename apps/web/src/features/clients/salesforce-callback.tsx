"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { Button, LinkButton } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import { api, run } from "@/lib/api/client";
import { toApiError, type ApiError } from "@/lib/api/errors";
import { useInvalidate } from "@/lib/api/hooks";

/**
 * Salesforce redirects here (ADR-0012). We POST {code,state} to the authenticated API exactly once, then move on.
 * The code is a credential: it is never logged and is removed from the URL immediately.
 */
export function SalesforceCallback() {
  const params = useSearchParams();
  const router = useRouter();
  const toast = useToast();
  const invalidate = useInvalidate();
  const started = useRef(false);
  const [error, setError] = useState<ApiError | null>(null);
  const code = params.get("code");
  const state = params.get("state");
  const sfError = params.get("error_description") ?? params.get("error");

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    // Strip the one-time code from the address bar / history before doing anything else.
    window.history.replaceState(null, "", "/salesforce/callback");
    if (sfError || !code || !state) {
      setError(toApiError(new Error(sfError ? `Salesforce reported an error: ${sfError}` : "The callback is missing its authorization code or state.")));
      return;
    }
    void (async () => {
      try {
        const conn = await run(api.POST("/api/v1/salesforce/oauth/callback", { body: { code, state } }));
        await Promise.all([invalidate("connections"), invalidate("dashboard")]);
        toast.success(`Connected ${conn.label}`, `${conn.org_name ?? conn.sf_org_id} — verified as ${conn.org_type.replace("_", " ")}.`);
        router.replace(`/clients/${conn.client_id}`);
      } catch (e) {
        const err = toApiError(e);
        toast.error(err, "Could not connect the Salesforce org");
        setError(err);
      }
    })();
  }, [code, state, sfError, router, toast, invalidate]);

  if (error) {
    return (
      <div className="mx-auto max-w-lg space-y-4 py-12">
        <ApiErrorPanel error={error} title="Salesforce connection failed" />
        <div className="flex gap-2">
          <LinkButton href="/clients" variant="primary">
            Back to clients
          </LinkButton>
          <Button onClick={() => router.back()}>Go back</Button>
        </div>
      </div>
    );
  }
  return (
    <div role="status" className="mx-auto flex max-w-md flex-col items-center gap-3 py-24 text-center">
      <Spinner className="h-6 w-6" />
      <p className="text-sm font-medium">Finishing the Salesforce connection…</p>
      <p className="text-[13px] text-muted">Verifying the org identity and encrypting the tokens.</p>
    </div>
  );
}

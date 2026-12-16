"use client";

import { useState, type FormEvent } from "react";
import { z } from "zod";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { EnvironmentBadge } from "@/components/EnvironmentBadge";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/form";
import { api, run } from "@/lib/api/client";
import { fieldErrorMap } from "@/lib/api/errors";
import { useApiMutation } from "@/lib/api/hooks";
import type { OrgType } from "@/lib/api/types";
import { ENV_META } from "@/lib/status";

const schema = z.object({ label: z.string().trim().min(2, "Use at least 2 characters.").max(200), environment: z.enum(["sandbox", "developer_edition", "production"]) });

/** Starts the Salesforce OAuth flow. The declared environment is only a hint; the API re-derives the real one from the org. */
export function ConnectDialog({ clientId, open, onOpenChange }: { clientId: string; open: boolean; onOpenChange: (o: boolean) => void }) {
  const [environment, setEnvironment] = useState<OrgType>("sandbox");
  const [label, setLabel] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});

  const start = useApiMutation(
    (v: { environment: OrgType; label: string }, idem) =>
      run(api.POST("/api/v1/clients/{client_id}/salesforce/connect", { params: { path: { client_id: clientId } }, body: v, headers: { "Idempotency-Key": idem } })),
    {
      toastError: false,
      onSuccess: (r) => {
        // Salesforce is an external origin: a full navigation is required.
        window.location.assign(r.authorize_url);
      },
    },
  );

  function submit(e: FormEvent) {
    e.preventDefault();
    const parsed = schema.safeParse({ label, environment });
    if (!parsed.success) {
      const m: Record<string, string> = {};
      for (const i of parsed.error.issues) m[String(i.path[0])] ??= i.message;
      setErrors(m);
      return;
    }
    setErrors({});
    start.mutate(parsed.data, { onError: (err) => setErrors(fieldErrorMap(err)) });
  }

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Connect a Salesforce org"
      description="You will be redirected to Salesforce to authorize AgentForge. Tokens are encrypted at rest and never shown in the browser."
      dismissible={!start.isPending}
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={start.isPending}>
            Cancel
          </Button>
          <Button type="submit" form="connect-form" variant={environment === "production" ? "danger" : "primary"} loading={start.isPending || start.isSuccess}>
            Continue to Salesforce
          </Button>
        </>
      }
    >
      <form id="connect-form" onSubmit={submit} noValidate className="space-y-4">
        <Field label="Environment" required hint={ENV_META[environment].description} error={errors["environment"]}>
          {(p) => (
            <Select {...p} value={environment} onChange={(e) => setEnvironment(e.target.value as OrgType)}>
              <option value="sandbox">Sandbox</option>
              <option value="developer_edition">Developer Edition</option>
              <option value="production">Production</option>
            </Select>
          )}
        </Field>
        {environment === "production" ? (
          <Alert tone="danger" title="You are connecting a PRODUCTION org">
            Deploying to production is high-risk. It stays blocked until an Owner enables production deployments in the tenant policy and marks this connection deploy-enabled, and every
            deployment still needs a validated package, passing tests in a non-production org, and a separate approver. The environment is verified from the org itself after you authorize.
          </Alert>
        ) : (
          <p className="text-[13px] text-muted">
            <EnvironmentBadge orgType={environment} size="sm" /> The environment is verified from the org after you authorize, never trusted from this form.
          </p>
        )}
        <Field label="Connection label" required hint="A name your team will recognise, e.g. “Acme UAT sandbox”." error={errors["label"]}>
          {(p) => <Input {...p} value={label} onChange={(e) => setLabel(e.target.value)} maxLength={200} />}
        </Field>
        <ApiErrorPanel error={start.error} title="Could not start the connection" />
      </form>
    </Dialog>
  );
}

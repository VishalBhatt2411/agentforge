"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { z } from "zod";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardBody } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/form";
import { api, run } from "@/lib/api/client";
import { fieldErrorMap, toApiError } from "@/lib/api/errors";
import { setActiveOrgId } from "@/lib/api/org-store";
import type { Me } from "@/lib/api/types";
import { ME_KEY } from "./context";

const schema = z.object({ name: z.string().trim().min(2, "Use at least 2 characters.").max(200) });

/** First-run: the user belongs to no active organization yet. */
export function Onboarding({ me }: { me: Me }) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [pending, setPending] = useState(false);
  const suspended = me.memberships.filter((m) => m.status !== "active");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const parsed = schema.safeParse({ name });
    if (!parsed.success) {
      setFieldErrors({ name: parsed.error.issues[0]?.message ?? "Invalid name." });
      return;
    }
    setFieldErrors({});
    setError(null);
    setPending(true);
    try {
      const org = await run(api.POST("/api/v1/organizations", { body: { name: parsed.data.name } }));
      setActiveOrgId(org.id);
      await qc.invalidateQueries({ queryKey: ME_KEY });
    } catch (err) {
      setFieldErrors(fieldErrorMap(err));
      setError(toApiError(err));
    } finally {
      setPending(false);
    }
  }

  return (
    <main id="main" tabIndex={-1} className="flex min-h-screen items-center justify-center p-4">
      <div className="w-full max-w-md space-y-5">
        <div className="text-center">
          <h1 className="text-2xl font-semibold tracking-tight">Create your organization</h1>
          <p className="mt-1 text-sm text-muted">
            Welcome{me.name ? `, ${me.name}` : ""}. An organization is your partner workspace — clients, projects, members and audit log all live inside it.
          </p>
        </div>
        {suspended.length > 0 ? (
          <Alert tone="warning" title="Suspended memberships">
            Your membership in {suspended.map((m) => m.organization_name).join(", ")} is suspended. Contact an Owner or Admin.
          </Alert>
        ) : null}
        <Card>
          <CardBody>
            <form onSubmit={(e) => void submit(e)} noValidate className="space-y-4">
              <Field label="Organization name" required error={fieldErrors["name"]} hint="You become its Owner. You can invite teammates afterwards.">
                {(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} placeholder="Acme Partners" />}
              </Field>
              <ApiErrorPanel error={error} title="Could not create the organization" />
              <Button type="submit" variant="primary" size="lg" className="w-full" loading={pending}>
                Create organization
              </Button>
            </form>
          </CardBody>
        </Card>
      </div>
    </main>
  );
}

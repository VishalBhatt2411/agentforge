"use client";

import { useState } from "react";
import { Alert } from "@/components/ui/alert";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Switch } from "@/components/ui/form";
import { useSession } from "@/features/session/context";
import { api, run } from "@/lib/api/client";
import { useApiMutation } from "@/lib/api/hooks";
import type { Connection } from "@/lib/api/types";
import { useOrganization } from "@/lib/api/queries";

/** OWNER-only switch that lets deployments target a production connection. Enabling needs a typed confirmation. */
export function DeployEnabledControl({ connection }: { connection: Connection }) {
  const { can } = useSession();
  const org = useOrganization();
  const [open, setOpen] = useState(false);
  const allowed = can("policy.manage");
  const policyOn = org.data?.policy?.production_deployments_enabled === true;
  const enabling = !connection.deploy_enabled;
  const phrase = connection.org_name ?? connection.sf_org_id;

  const patch = useApiMutation(
    (enable: boolean, idem) =>
      run(api.PATCH("/api/v1/salesforce/connections/{connection_id}", { params: { path: { connection_id: connection.id } }, body: { deploy_enabled: enable }, headers: { "Idempotency-Key": idem } })),
    { toastError: false, invalidate: [["connections"], ["connection", connection.id]], success: (_, v) => (v ? "Deployments enabled for this production connection" : "Deployments disabled for this connection"), onSuccess: () => setOpen(false) },
  );

  return (
    <div className="rounded-md border border-danger/30 bg-danger-soft/40 p-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p id={`de-${connection.id}`} className="text-sm font-semibold text-ink">
            Allow deployments to this production org
          </p>
          <p className="mt-0.5 text-[13px] text-muted">
            One of the production safeguards. Only an Owner can change it, and it has no effect unless the tenant policy “Production deployments” is also on
            {org.data ? ` (currently ${policyOn ? "on" : "off"})` : ""}.
          </p>
        </div>
        <Switch
          checked={connection.deploy_enabled}
          label="Allow deployments to this production org"
          describedBy={`de-${connection.id}`}
          disabled={!allowed || patch.isPending}
          onCheckedChange={() => setOpen(true)}
        />
      </div>
      {!allowed ? <p className="mt-2 text-xs text-muted">Only an Owner can change this setting.</p> : null}
      <ConfirmDialog
        open={open}
        onOpenChange={(o) => {
          setOpen(o);
          if (!o) patch.reset();
        }}
        title={enabling ? "Enable deployments to production?" : "Disable deployments to production?"}
        confirmLabel={enabling ? "Enable production deployments" : "Disable"}
        variant={enabling ? "danger" : "primary"}
        {...(enabling ? { typedConfirmation: phrase } : {})}
        pending={patch.isPending}
        error={patch.error}
        onConfirm={() => patch.mutate(enabling)}
      >
        {enabling ? (
          <Alert tone="danger" title="Consequence">
            Approved deployments of validated packages may be executed against <strong>{phrase}</strong>, a live production org, by the worker. Every deployment is still bound to its approval and
            re-verified immediately before execution, and agents are never activated automatically. This change is recorded in the audit log.
          </Alert>
        ) : (
          <p className="text-sm text-muted">New production deployments to this connection will be blocked. Existing approvals will fail pre-flight.</p>
        )}
      </ConfirmDialog>
    </div>
  );
}

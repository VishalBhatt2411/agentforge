"use client";

import { Rocket } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { ChecksumView } from "@/components/ChecksumView";
import { EnvironmentBadge } from "@/components/EnvironmentBadge";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Field, Select, Textarea } from "@/components/ui/form";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { DeploymentTable } from "@/features/deployments/deployment-table";
import { useSession } from "@/features/session/context";
import { api, run } from "@/lib/api/client";
import { useApiMutation } from "@/lib/api/hooks";
import { useConnections, useProjectDeployments } from "@/lib/api/queries";
import type { Package, Project } from "@/lib/api/types";

function RequestDialog({ project, pkg, open, onOpenChange }: { project: Project; pkg: Package; open: boolean; onOpenChange: (o: boolean) => void }) {
  const router = useRouter();
  const conns = useConnections({ clientId: project.client_id });
  const connected = (conns.data ?? []).filter((c) => c.status === "connected");
  const [connectionId, setConnectionId] = useState(project.connection_id);
  const [notes, setNotes] = useState("");
  const selected = connected.find((c) => c.id === connectionId);

  const create = useApiMutation(
    (v: { connectionId: string; notes: string }, idem) =>
      run(
        api.POST("/api/v1/projects/{project_id}/deployments", {
          params: { path: { project_id: project.id } },
          body: { package_id: pkg.id, connection_id: v.connectionId, notes: v.notes || null },
          headers: { "Idempotency-Key": idem },
        }),
      ),
    { toastError: false, success: "Deployment created as a draft", invalidate: ["deployments", "dashboard"], onSuccess: (d) => router.push(`/deployments/${d.id}`) },
  );

  function submit(e: FormEvent) {
    e.preventDefault();
    create.mutate({ connectionId, notes: notes.trim() });
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        onOpenChange(o);
        if (!o) create.reset();
      }}
      title="Request a deployment"
      description="This creates a draft bound to this exact package and target org. Nothing is deployed until it is submitted, approved by a different person, and executed."
      dismissible={!create.isPending}
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={create.isPending}>
            Cancel
          </Button>
          <Button type="submit" form="deploy-form" variant={selected?.org_type === "production" ? "danger" : "primary"} loading={create.isPending} disabled={!selected}>
            Create deployment draft
          </Button>
        </>
      }
    >
      <form id="deploy-form" onSubmit={submit} className="space-y-4">
        <div>
          <p className="mb-1 text-xs font-medium uppercase tracking-wide text-faint">Package checksum</p>
          <ChecksumView checksum={pkg.checksum} variant="block" />
        </div>
        <Field label="Target Salesforce org" required>
          {(p) => (
            <Select {...p} value={connectionId} onChange={(e) => setConnectionId(e.target.value)}>
              {connected.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label} — {c.org_type.replace("_", " ")} ({c.sf_org_id})
                </option>
              ))}
            </Select>
          )}
        </Field>
        {selected ? (
          <p className="flex flex-wrap items-center gap-2 text-[13px] text-muted">
            <EnvironmentBadge orgType={selected.org_type} /> Org ID <code className="font-mono text-xs">{selected.sf_org_id}</code>
          </p>
        ) : null}
        {selected?.org_type === "production" ? (
          <Alert tone="danger" title="Production target — extra safeguards apply">
            Requires: tenant policy “production deployments” on, this connection deploy-enabled, a successful check-only validation of this package within the freshness window, passing agent tests in a
            non-production org, and approval by a different Owner/Admin (self-approval is always denied). The worker re-verifies all of this immediately before running.
          </Alert>
        ) : null}
        <Field label="Notes" hint="Optional context for the approver.">
          {(p) => <Textarea {...p} rows={3} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />}
        </Field>
        <ApiErrorPanel error={create.error} title="The deployment could not be created" />
      </form>
    </Dialog>
  );
}

export function DeploymentsTab({ project, pkg }: { project: Project; pkg: Package | undefined }) {
  const { can } = useSession();
  const [open, setOpen] = useState(false);
  const list = useProjectDeployments(project.id);
  const rows = [...(list.data ?? [])].sort((a, b) => b.created_at.localeCompare(a.created_at));

  return (
    <Card>
      <CardHeader
        title="Deployments"
        description="Every deployment is bound to one package checksum and one target org."
        actions={
          can("deployments.request") && pkg ? (
            <Button variant="primary" size="sm" icon={<Rocket aria-hidden className="h-3.5 w-3.5" />} onClick={() => setOpen(true)} disabled={pkg.status === "superseded"}>
              Request deployment
            </Button>
          ) : undefined
        }
      />
      {list.isPending ? (
        <div className="p-5">
          <SkeletonBlock rows={2} label="Loading deployments" />
        </div>
      ) : list.isError ? (
        <div className="p-5">
          <ApiErrorPanel error={list.error} />
        </div>
      ) : rows.length === 0 ? (
        <EmptyState
          icon={<Rocket className="h-5 w-5" />}
          title="No deployments yet"
          description={pkg ? "Request a deployment of the current package. It needs a passing validation and, for production, passing tests." : "Generate, validate and test a package before requesting a deployment."}
        />
      ) : (
        <DeploymentTable rows={rows} caption="Project deployments" />
      )}
      {open && pkg ? <RequestDialog project={project} pkg={pkg} open={open} onOpenChange={setOpen} /> : null}
    </Card>
  );
}

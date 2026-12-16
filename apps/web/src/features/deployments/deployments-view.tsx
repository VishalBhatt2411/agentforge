"use client";

import { CheckSquare, Rocket } from "lucide-react";
import { useState } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { PageHeader } from "@/components/PageHeader";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Select } from "@/components/ui/form";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { useSession } from "@/features/session/context";
import { useDeployments } from "@/lib/api/queries";
import { DeploymentTable } from "./deployment-table";

const STATUSES = ["draft", "pending_approval", "approved", "deploying", "succeeded", "failed", "rejected"] as const;

export function DeploymentsView() {
  const [status, setStatus] = useState("");
  const q = useDeployments(status || undefined);
  const rows = q.data ?? [];
  return (
    <>
      <PageHeader title="Deployments" description="Every deployment is bound to one package checksum and one target org." />
      <Card>
        <div className="border-b border-line p-4">
          <label htmlFor="dep-status" className="mb-1 block text-xs font-medium text-muted">
            Status
          </label>
          <Select id="dep-status" className="max-w-xs" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {s.replace("_", " ")}
              </option>
            ))}
          </Select>
        </div>
        {q.isPending ? (
          <div className="p-5">
            <SkeletonBlock rows={4} label="Loading deployments" />
          </div>
        ) : q.isError ? (
          <div className="p-5">
            <ApiErrorPanel error={q.error} title="Could not load deployments" />
          </div>
        ) : rows.length === 0 ? (
          <EmptyState icon={<Rocket className="h-5 w-5" />} title="No deployments" description={status ? "No deployments have this status." : "Request a deployment from a project once its package is validated and tested."} />
        ) : (
          <DeploymentTable rows={rows} caption="Deployments" showRequester />
        )}
      </Card>
    </>
  );
}

export function ApprovalsView() {
  const { can } = useSession();
  const q = useDeployments("pending_approval", 15_000);
  const rows = q.data ?? [];
  return (
    <>
      <PageHeader title="Approvals inbox" description="Deployments waiting for an Owner or Admin decision. Open one to review exactly what it is bound to." />
      <Card>
        {q.isPending ? (
          <div className="p-5">
            <SkeletonBlock rows={3} label="Loading approvals" />
          </div>
        ) : q.isError ? (
          <div className="p-5">
            <ApiErrorPanel error={q.error} title="Could not load approvals" />
          </div>
        ) : rows.length === 0 ? (
          <EmptyState icon={<CheckSquare className="h-5 w-5" />} title="Inbox zero" description="No deployments are waiting for approval." />
        ) : (
          <DeploymentTable rows={rows} caption="Deployments pending approval" showRequester />
        )}
      </Card>
      {!can("deployments.approve") ? <p className="mt-3 text-[13px] text-muted">Your role can see this list but cannot approve or reject deployments.</p> : null}
    </>
  );
}

"use client";

import { Database, Play, PlugZap, Unplug } from "lucide-react";
import { useState } from "react";
import { EnvironmentBadge } from "@/components/EnvironmentBadge";
import { JobProgress } from "@/components/JobProgress";
import { StatusBadge } from "@/components/StatusBadge";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { CopyButton } from "@/components/ui/copy-button";
import { useSession } from "@/features/session/context";
import { api, run, runVoid } from "@/lib/api/client";
import { useApiMutation, useInvalidate, useTrackJob } from "@/lib/api/hooks";
import type { Connection } from "@/lib/api/types";
import { formatDateTime, formatRelative } from "@/lib/format";
import { asRecord, asString } from "@/lib/narrow";
import { DeployEnabledControl } from "./deploy-enabled-control";
import { InventoryViewer } from "./inventory-viewer";

export function ConnectionCard({ connection: c, onReconnect }: { connection: Connection; onReconnect: () => void }) {
  const { can } = useSession();
  const invalidate = useInvalidate();
  const track = useTrackJob();
  const [jobId, setJobId] = useState<string | null>(null);
  const [inventoryOpen, setInventoryOpen] = useState(false);
  const [disconnectOpen, setDisconnectOpen] = useState(false);
  const manage = can("connections.manage");
  const usable = c.status === "connected";
  const readiness = asString(asRecord(c.readiness)["status"]);

  const test = useApiMutation((_: void, idem) => run(api.POST("/api/v1/salesforce/connections/{connection_id}/test", { params: { path: { connection_id: c.id } }, headers: { "Idempotency-Key": idem } })), {
    invalidate: [["connections"], ["connection", c.id]],
  });
  const discover = useApiMutation((_: void, idem) => run(api.POST("/api/v1/salesforce/connections/{connection_id}/discover", { params: { path: { connection_id: c.id } }, headers: { "Idempotency-Key": idem } })), {
    onSuccess: (job) => {
      setJobId(job.id);
      track(job, `Discover ${c.label}`, `/clients/${c.client_id}`);
      void invalidate("dashboard");
    },
  });
  const disconnect = useApiMutation((_: void, idem) => runVoid(api.DELETE("/api/v1/salesforce/connections/{connection_id}", { params: { path: { connection_id: c.id } }, headers: { "Idempotency-Key": idem } })), {
    toastError: false,
    success: "Connection disconnected",
    invalidate: [["connections"], ["connection", c.id], ["dashboard"]],
    onSuccess: () => setDisconnectOpen(false),
  });

  return (
    <Card className="space-y-4 p-5" aria-label={`Connection ${c.label}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-[15px] font-semibold text-ink">{c.label}</h3>
            <EnvironmentBadge orgType={c.org_type} />
            <StatusBadge status={c.status} />
          </div>
          <p className="text-[13px] text-muted">
            {c.org_name ?? "Unnamed org"} · <code className="font-mono text-xs">{c.sf_org_id}</code> <CopyButton value={c.sf_org_id} label="Copy Salesforce org ID" />
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" icon={<Database aria-hidden className="h-3.5 w-3.5" />} onClick={() => setInventoryOpen(true)}>
            Inventory
          </Button>
          {manage && usable ? (
            <>
              <Button size="sm" icon={<Play aria-hidden className="h-3.5 w-3.5" />} loading={discover.isPending} onClick={() => discover.mutate()}>
                Discover
              </Button>
              <Button size="sm" variant="ghost" icon={<PlugZap aria-hidden className="h-3.5 w-3.5" />} loading={test.isPending} onClick={() => test.mutate()}>
                Test
              </Button>
            </>
          ) : null}
          {manage && c.status !== "disconnected" ? (
            <Button size="sm" variant="danger-outline" icon={<Unplug aria-hidden className="h-3.5 w-3.5" />} onClick={() => setDisconnectOpen(true)}>
              Disconnect
            </Button>
          ) : null}
        </div>
      </div>

      {c.org_type === "production" ? (
        <Alert tone="danger" title="Production org">
          Changes here affect a live Salesforce org. Production deployments are gated by policy, a deploy-enabled connection, fresh validation, passing non-production tests and a separate approver.
        </Alert>
      ) : null}
      {c.status === "expired" || c.status === "revoked" || c.status === "error" ? (
        <Alert tone="warning" title={`Connection ${c.status}`}>
          Salesforce rejected or lost this authorization. {manage ? "Reconnect to restore access." : "Ask a teammate with connection access to reconnect."}
          {manage ? (
            <div className="mt-2">
              <Button size="sm" variant="primary" onClick={onReconnect}>
                Reconnect
              </Button>
            </div>
          ) : null}
        </Alert>
      ) : null}
      {test.data ? (
        <Alert tone={test.data.ok ? "success" : "danger"} live title={test.data.ok ? "Connection verified" : "Connection test failed"}>
          {test.data.message}
        </Alert>
      ) : null}

      <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
        <Fact label="Instance URL" value={<span className="break-all">{c.instance_url}</span>} />
        <Fact label="Connected user" value={c.username ?? "—"} />
        <Fact label="API version" value={c.api_version ?? "—"} />
        <Fact label="Last verified" value={c.last_verified_at ? `${formatRelative(c.last_verified_at)} (${formatDateTime(c.last_verified_at)})` : "Never"} />
        <Fact label="Agentforce readiness" value={readiness ? <StatusBadge status={readiness} /> : "Not discovered yet"} />
        <Fact
          label="OAuth scopes"
          value={
            c.scopes.length ? (
              <span className="flex flex-wrap gap-1">
                {c.scopes.map((s) => (
                  <code key={s} className="rounded bg-code px-1.5 py-0.5 font-mono text-xs">
                    {s}
                  </code>
                ))}
              </span>
            ) : (
              "—"
            )
          }
        />
      </dl>

      {jobId ? <JobProgress jobId={jobId} label="Org discovery" onFinished={() => void invalidate("inventory", c.id)} /> : null}
      {c.org_type === "production" && c.status !== "disconnected" ? <DeployEnabledControl connection={c} /> : null}

      <InventoryViewer connectionId={c.id} label={c.label} open={inventoryOpen} onOpenChange={setInventoryOpen} />
      <ConfirmDialog
        open={disconnectOpen}
        onOpenChange={(o) => {
          setDisconnectOpen(o);
          if (!o) disconnect.reset();
        }}
        title="Disconnect this Salesforce org?"
        description="Stored tokens are revoked and deleted. Projects using this connection can no longer discover, validate, test or deploy until it is reconnected."
        confirmLabel="Disconnect"
        variant="danger"
        pending={disconnect.isPending}
        error={disconnect.error}
        onConfirm={() => disconnect.mutate()}
      />
    </Card>
  );
}

function Fact({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs font-medium uppercase tracking-wide text-faint">{label}</dt>
      <dd className="mt-0.5 break-words text-ink">{value}</dd>
    </div>
  );
}

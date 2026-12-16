"use client";

import { Link2 } from "lucide-react";
import { useState } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { useSession } from "@/features/session/context";
import { useConnections } from "@/lib/api/queries";
import { ConnectDialog } from "./connect-dialog";
import { ConnectionCard } from "./connection-card";

export function ConnectionsSection({ clientId }: { clientId: string }) {
  const { can } = useSession();
  const [open, setOpen] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const q = useConnections({ clientId, includeDisconnected: showAll });
  const manage = can("connections.manage");

  return (
    <section aria-labelledby="connections-heading" className="space-y-4">
      <Card>
        <CardHeader
          title={<span id="connections-heading">Salesforce connections</span>}
          description="OAuth connections to this client's orgs. The environment type is verified from the org itself."
          actions={
            <>
              <label className="flex items-center gap-2 text-[13px] text-muted">
                <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} className="h-4 w-4 accent-[var(--accent)]" />
                Show disconnected
              </label>
              {manage ? (
                <Button variant="primary" size="sm" icon={<Link2 aria-hidden className="h-3.5 w-3.5" />} onClick={() => setOpen(true)}>
                  Connect org
                </Button>
              ) : null}
            </>
          }
        />
        <div className="p-5">
          {q.isPending ? <SkeletonBlock rows={2} label="Loading connections" /> : null}
          {q.isError ? <ApiErrorPanel error={q.error} title="Could not load connections" /> : null}
          {q.data && q.data.length === 0 ? (
            <EmptyState
              icon={<Link2 className="h-5 w-5" />}
              title="No Salesforce org connected"
              description="Connect a Sandbox, Developer Edition or Production org to discover metadata and deploy agents."
              action={
                manage ? (
                  <Button variant="primary" onClick={() => setOpen(true)}>
                    Connect an org
                  </Button>
                ) : (
                  <p className="text-[13px] text-muted">Ask an Owner, Admin or Architect to connect an org.</p>
                )
              }
            />
          ) : null}
          {q.data && q.data.length > 0 ? (
            <div className="space-y-4">
              {q.data.map((c) => (
                <ConnectionCard key={c.id} connection={c} onReconnect={() => setOpen(true)} />
              ))}
            </div>
          ) : null}
        </div>
      </Card>
      {open ? <ConnectDialog clientId={clientId} open={open} onOpenChange={setOpen} /> : null}
    </section>
  );
}

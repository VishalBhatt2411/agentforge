"use client";

import { useState } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { StatusBadge } from "@/components/StatusBadge";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { Table, TD, TH, THead, TR } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { isApiError } from "@/lib/api/errors";
import { useInventory } from "@/lib/api/queries";
import { formatDateTime } from "@/lib/format";
import { asBoolean, asRecord, asRecordArray, asString, asStringArray, isRecord, type JsonRecord } from "@/lib/narrow";

function ItemTable({ items, empty }: { items: JsonRecord[]; empty: string }) {
  if (items.length === 0) return <EmptyState title={empty} />;
  return (
    <Table aria-label={empty}>
      <THead>
        <tr>
          <TH>API name</TH>
          <TH>Label</TH>
          <TH>Details</TH>
        </tr>
      </THead>
      <tbody>
        {items.map((it, i) => (
          <TR key={`${asString(it["name"]) ?? i}-${i}`}>
            <TD className="font-mono text-[13px]">{asString(it["name"]) ?? "—"}</TD>
            <TD>{asString(it["label"]) ?? "—"}</TD>
            <TD className="space-x-1">
              {asBoolean(it["custom"]) ? <Badge>custom</Badge> : null}
              {asString(it["namespace"]) ? <Badge>ns: {asString(it["namespace"])}</Badge> : null}
              {asString(it["type"]) ? <Badge>{asString(it["type"])}</Badge> : null}
            </TD>
          </TR>
        ))}
      </tbody>
    </Table>
  );
}

function ObjectTable({ objects }: { objects: JsonRecord[] }) {
  const [openName, setOpenName] = useState<string | null>(null);
  if (objects.length === 0) return <EmptyState title="No objects in the snapshot" />;
  return (
    <ul className="divide-y divide-line rounded-md border border-line">
      {objects.map((o, i) => {
        const name = asString(o["name"]) ?? `object-${i}`;
        const fields = asRecordArray(o["fields"]);
        const access = asRecord(o["access"]);
        const open = openName === name;
        return (
          <li key={name}>
            <button
              type="button"
              aria-expanded={open}
              onClick={() => setOpenName(open ? null : name)}
              className="flex w-full flex-wrap items-center gap-2 px-4 py-2.5 text-left hover:bg-subtle/50"
            >
              <span className="font-mono text-[13px] font-medium">{name}</span>
              <span className="text-[13px] text-muted">{asString(o["label"])}</span>
              {asBoolean(o["custom"]) ? <Badge>custom</Badge> : null}
              <span className="ml-auto text-xs text-faint">{fields.length} fields</span>
              {(["queryable", "createable", "updateable", "deletable"] as const).map((k) => (access[k] === true ? <Badge key={k} tone="info">{k}</Badge> : null))}
            </button>
            {open ? (
              <div className="border-t border-line bg-subtle/30 p-3">
                {asBoolean(o["fields_truncated"]) ? (
                  <p className="mb-2 text-xs text-warn-soft-ink">Field list was truncated at discovery time.</p>
                ) : null}
                <Table aria-label={`Fields of ${name}`}>
                  <THead>
                    <tr>
                      <TH>Field</TH>
                      <TH>Type</TH>
                      <TH>Flags</TH>
                      <TH>References</TH>
                    </tr>
                  </THead>
                  <tbody>
                    {fields.map((f, j) => (
                      <TR key={`${asString(f["name"]) ?? j}-${j}`}>
                        <TD className="font-mono text-xs">{asString(f["name"]) ?? "—"}</TD>
                        <TD className="text-xs">{asString(f["type"]) ?? "—"}</TD>
                        <TD className="space-x-1 text-xs">
                          {asBoolean(f["required"]) ? <Badge tone="warning">required</Badge> : null}
                          {asBoolean(f["createable"]) ? null : <Badge>read-only on create</Badge>}
                        </TD>
                        <TD className="text-xs">{asStringArray(f["reference_to"]).join(", ") || "—"}</TD>
                      </TR>
                    ))}
                  </tbody>
                </Table>
              </div>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

export function InventoryViewer({ connectionId, label, open, onOpenChange }: { connectionId: string; label: string; open: boolean; onOpenChange: (o: boolean) => void }) {
  const q = useInventory(connectionId, open);
  const snap = q.data;
  const readiness = asRecord(snap?.agentforce);
  const readinessStatus = asString(readiness["status"]) ?? "unknown";
  const signals = isRecord(readiness["signals"]) ? readiness["signals"] : {};

  return (
    <Dialog open={open} onOpenChange={onOpenChange} size="xl" title={`Inventory — ${label}`} description="A metadata-only snapshot of the org. Names and labels come from Salesforce and are displayed as untrusted text.">
      {q.isPending ? <SkeletonBlock rows={4} label="Loading inventory" /> : null}
      {q.isError ? (
        isApiError(q.error) && q.error.status === 404 ? (
          <EmptyState title="No inventory yet" description="Run Discover on this connection to take the first snapshot." />
        ) : (
          <ApiErrorPanel error={q.error} title="Could not load the inventory" />
        )
      ) : null}
      {snap ? (
        <Tabs defaultValue="summary">
          <TabsList aria-label="Inventory sections">
            <TabsTrigger value="summary">Summary</TabsTrigger>
            <TabsTrigger value="objects">Objects ({snap.objects.length})</TabsTrigger>
            <TabsTrigger value="permsets">Permission sets ({snap.permission_sets.length})</TabsTrigger>
            <TabsTrigger value="flows">Flows ({snap.flows.length})</TabsTrigger>
            <TabsTrigger value="apex">Apex actions ({snap.apex_actions.length})</TabsTrigger>
          </TabsList>
          <TabsContent value="summary" className="space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              <span className="text-sm font-medium">Agentforce readiness</span>
              <StatusBadge status={readinessStatus} />
              <span className="text-xs text-faint">heuristic — confirm entitlement in Salesforce Setup</span>
            </div>
            {asString(readiness["note"]) ? <p className="text-[13px] text-muted">{asString(readiness["note"])}</p> : null}
            {Object.keys(signals).length > 0 ? (
              <ul className="flex flex-wrap gap-2" aria-label="Readiness signals">
                {Object.entries(signals).map(([k, v]) => (
                  <li key={k}>
                    <Badge tone={v === true ? "success" : "neutral"}>
                      {k}: {v === true ? "visible" : "not visible"}
                    </Badge>
                  </li>
                ))}
              </ul>
            ) : null}
            <dl className="grid gap-3 text-sm sm:grid-cols-3">
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-faint">Snapshot status</dt>
                <dd>
                  <StatusBadge status={snap.status} />
                </dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-faint">API version</dt>
                <dd>{snap.api_version}</dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-faint">Completed</dt>
                <dd>{formatDateTime(snap.completed_at)}</dd>
              </div>
            </dl>
            {snap.warnings.length > 0 ? (
              <Alert tone="warning" title={`${snap.warnings.length} discovery warning${snap.warnings.length === 1 ? "" : "s"}`}>
                <ul className="list-disc pl-4">
                  {snap.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              </Alert>
            ) : null}
          </TabsContent>
          <TabsContent value="objects">
            <ObjectTable objects={snap.objects} />
          </TabsContent>
          <TabsContent value="permsets">
            <ItemTable items={snap.permission_sets} empty="No permission sets discovered" />
          </TabsContent>
          <TabsContent value="flows">
            <ItemTable items={snap.flows} empty="No invocable flows discovered" />
          </TabsContent>
          <TabsContent value="apex">
            <ItemTable items={snap.apex_actions} empty="No invocable Apex actions discovered" />
          </TabsContent>
        </Tabs>
      ) : null}
    </Dialog>
  );
}

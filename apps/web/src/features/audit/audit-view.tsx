"use client";

import { ChevronDown, ChevronRight, ScrollText } from "lucide-react";
import { Fragment, useState } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { PageHeader } from "@/components/PageHeader";
import { RequestIdChip } from "@/components/RequestIdChip";
import { Alert } from "@/components/ui/alert";
import { ScrollRegion } from "@/components/ui/scroll-region";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/form";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { Table, TD, TH, THead, TR } from "@/components/ui/table";
import { useMemberLookup } from "@/features/common/lookups";
import { useSession } from "@/features/session/context";
import { useAuditEvents } from "@/lib/api/queries";
import type { AuditEvent } from "@/lib/api/types";
import { formatDateTime, shortId } from "@/lib/format";

function PayloadViewer({ event }: { event: AuditEvent }) {
  const keys = Object.keys(event.payload);
  return (
    <div className="space-y-2">
      {keys.length === 0 ? (
        <p className="text-[13px] text-muted">No payload.</p>
      ) : (
        // Values are shown exactly as stored; the server redacts secrets and redacted values remain redacted here.
        <ScrollRegion as="pre" label="Event payload" className="max-h-72 overflow-auto rounded-md bg-code p-3 font-mono text-xs">
          {JSON.stringify(event.payload, null, 2)}
        </ScrollRegion>
      )}
      <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
        <span>
          Event ID <code>{event.id}</code>
        </span>
        <RequestIdChip requestId={event.request_id} />
      </div>
    </div>
  );
}

export function AuditView() {
  const { can } = useSession();
  const [draft, setDraft] = useState("");
  const [filter, setFilter] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const q = useAuditEvents({ ...(filter ? { eventType: filter } : {}) });
  const nameOf = useMemberLookup();
  const events = q.data?.pages.flatMap((p) => p.items) ?? [];

  if (!can("audit.read")) {
    return (
      <>
        <PageHeader title="Audit log" />
        <Alert tone="warning" title="Not available for your role">
          Only Owners and Admins can read the audit log.
        </Alert>
      </>
    );
  }

  return (
    <>
      <PageHeader title="Audit log" description="Append-only record of connection and policy changes, approvals, generation and deployments." />
      <Card>
        <form
          className="flex flex-wrap items-end gap-3 border-b border-line p-4"
          onSubmit={(e) => {
            e.preventDefault();
            setFilter(draft.trim());
            setOpen(null);
          }}
          role="search"
          aria-label="Filter audit events"
        >
          <div className="w-72">
            <label htmlFor="audit-type" className="mb-1 block text-xs font-medium text-muted">
              Event type
            </label>
            <Input id="audit-type" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="e.g. approval.approved" maxLength={100} />
          </div>
          <Button type="submit">Apply filter</Button>
          {filter ? (
            <Button
              variant="ghost"
              onClick={() => {
                setDraft("");
                setFilter("");
              }}
            >
              Clear
            </Button>
          ) : null}
        </form>
        {q.isPending ? (
          <div className="p-5">
            <SkeletonBlock rows={5} label="Loading audit events" />
          </div>
        ) : q.isError ? (
          <div className="p-5">
            <ApiErrorPanel error={q.error} title="Could not load the audit log" />
          </div>
        ) : events.length === 0 ? (
          <EmptyState icon={<ScrollText className="h-5 w-5" />} title="No events" description={filter ? "No events match this event type." : "Nothing has been recorded yet."} />
        ) : (
          <>
            <Table aria-label="Audit events">
              <THead>
                <tr>
                  <TH>
                    <span className="sr-only">Expand</span>
                  </TH>
                  <TH>When</TH>
                  <TH>Event</TH>
                  <TH>Actor</TH>
                  <TH className="max-sm:hidden">Target</TH>
                </tr>
              </THead>
              <tbody>
                {events.map((e) => {
                  const expanded = open === e.id;
                  return (
                    <Fragment key={e.id}>
                      <TR>
                        <TD className="w-8">
                          <button
                            type="button"
                            aria-expanded={expanded}
                            aria-label={`${expanded ? "Hide" : "Show"} payload of ${e.event_type}`}
                            onClick={() => setOpen(expanded ? null : e.id)}
                            className="rounded p-1 hover:bg-subtle"
                          >
                            {expanded ? <ChevronDown aria-hidden className="h-4 w-4" /> : <ChevronRight aria-hidden className="h-4 w-4" />}
                          </button>
                        </TD>
                        <TD className="whitespace-nowrap text-muted">{formatDateTime(e.created_at)}</TD>
                        <TD>
                          <code className="font-mono text-xs">{e.event_type}</code>
                        </TD>
                        <TD>{e.actor_id ? nameOf(e.actor_id) : <span className="text-muted">system</span>}</TD>
                        <TD className="text-[13px] text-muted max-sm:hidden">{e.target_type ? `${e.target_type} ${e.target_id ? shortId(e.target_id) : ""}` : "—"}</TD>
                      </TR>
                      {expanded ? (
                        <tr className="border-b border-line bg-subtle/30">
                          <td />
                          <td colSpan={4} className="px-4 py-3">
                            <PayloadViewer event={e} />
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  );
                })}
              </tbody>
            </Table>
            {q.hasNextPage ? (
              <div className="border-t border-line p-3 text-center">
                <Button variant="ghost" loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()}>
                  Load more
                </Button>
              </div>
            ) : null}
          </>
        )}
      </Card>
    </>
  );
}

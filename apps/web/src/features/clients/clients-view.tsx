"use client";

import { Building2, Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { PageHeader } from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { Table, TD, TH, THead, TR } from "@/components/ui/table";
import { useSession } from "@/features/session/context";
import { useClients } from "@/lib/api/queries";
import { formatDate } from "@/lib/format";
import { ClientFormDialog } from "./client-form-dialog";

export function ClientsView() {
  const { can } = useSession();
  const [open, setOpen] = useState(false);
  const q = useClients();
  const clients = q.data?.pages.flatMap((p) => p.items) ?? [];
  const write = can("projects.write");

  return (
    <>
      <PageHeader
        title="Clients"
        description="Companies you implement Agentforce for. Each client has its own Salesforce connections and projects."
        actions={
          write ? (
            <Button variant="primary" icon={<Plus aria-hidden className="h-4 w-4" />} onClick={() => setOpen(true)}>
              New client
            </Button>
          ) : undefined
        }
      />
      <Card>
        {q.isPending ? (
          <div className="p-5">
            <SkeletonBlock rows={4} label="Loading clients" />
          </div>
        ) : q.isError ? (
          <div className="p-5">
            <ApiErrorPanel error={q.error} title="Could not load clients" />
          </div>
        ) : clients.length === 0 ? (
          <EmptyState
            icon={<Building2 className="h-5 w-5" />}
            title="No clients yet"
            description="Create your first client, then connect their Salesforce org."
            action={
              write ? (
                <Button variant="primary" onClick={() => setOpen(true)}>
                  Create a client
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            <Table aria-label="Clients">
              <THead>
                <tr>
                  <TH>Name</TH>
                  <TH className="max-sm:hidden">Notes</TH>
                  <TH>Created</TH>
                </tr>
              </THead>
              <tbody>
                {clients.map((c) => (
                  <TR key={c.id}>
                    <TD>
                      <Link href={`/clients/${c.id}`} className="font-medium text-accent-fg hover:underline">
                        {c.name}
                      </Link>
                    </TD>
                    <TD className="max-w-md truncate text-muted max-sm:hidden">{c.notes ?? "—"}</TD>
                    <TD className="whitespace-nowrap text-muted">{formatDate(c.created_at)}</TD>
                  </TR>
                ))}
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
      {open ? <ClientFormDialog open={open} onOpenChange={setOpen} /> : null}
    </>
  );
}

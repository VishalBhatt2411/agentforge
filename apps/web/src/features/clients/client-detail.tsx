"use client";

import { Pencil } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { Button, buttonClass } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageSkeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/session/context";
import { useClient, useProjects } from "@/lib/api/queries";
import { useDocumentTitle } from "@/lib/use-document-title";
import { formatDate } from "@/lib/format";
import { ClientFormDialog } from "./client-form-dialog";
import { ConnectionsSection } from "./connections-section";

export function ClientDetail({ clientId }: { clientId: string }) {
  const { can } = useSession();
  const [edit, setEdit] = useState(false);
  const q = useClient(clientId);
  useDocumentTitle(q.data?.name);
  const projects = useProjects({ clientId });

  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ApiErrorPanel error={q.error} title="Could not load the client" />;
  const c = q.data;
  const list = projects.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <>
      <PageHeader
        title={c.name}
        description={c.notes ?? `Client since ${formatDate(c.created_at)}`}
        crumbs={[{ label: "Clients", href: "/clients" }, { label: c.name }]}
        actions={
          can("projects.write") ? (
            <Button icon={<Pencil aria-hidden className="h-4 w-4" />} onClick={() => setEdit(true)}>
              Edit
            </Button>
          ) : undefined
        }
      />
      <div className="space-y-6">
        <ConnectionsSection clientId={clientId} />
        <Card>
          <CardHeader
            title="Projects"
            actions={
              can("projects.write") ? (
                <Link href={`/projects?new=1&client=${clientId}`} className={buttonClass("secondary", "sm")}>
                  New project
                </Link>
              ) : undefined
            }
          />
          {list.length === 0 ? (
            <EmptyState title="No projects for this client" description="Projects hold requirements, the agent spec, the package and its deployments." />
          ) : (
            <ul className="divide-y divide-line">
              {list.map((p) => (
                <li key={p.id} className="flex items-center justify-between gap-3 px-5 py-3">
                  <Link href={`/projects/${p.id}`} className="-my-1 inline-block py-1 font-medium text-accent-fg hover:underline">
                    {p.name}
                  </Link>
                  <StatusBadge status={p.status} />
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      {edit ? <ClientFormDialog client={c} open={edit} onOpenChange={setEdit} /> : null}
    </>
  );
}

"use client";

import { FolderKanban, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState, type FormEvent } from "react";
import { z } from "zod";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { EnvironmentBadge } from "@/components/EnvironmentBadge";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { Table, TD, TH, THead, TR } from "@/components/ui/table";
import { useClientLookup, useConnectionLookup } from "@/features/common/lookups";
import { useSession } from "@/features/session/context";
import { api, run } from "@/lib/api/client";
import { fieldErrorMap } from "@/lib/api/errors";
import { useApiMutation } from "@/lib/api/hooks";
import { useClients, useConnections, useProjects } from "@/lib/api/queries";
import type { ProjectStatus } from "@/lib/api/types";
import { formatRelative } from "@/lib/format";
import { PROJECT_STAGES } from "@/lib/status";

const schema = z.object({
  clientId: z.uuid("Choose a client."),
  connectionId: z.uuid("Choose a connected Salesforce org."),
  name: z.string().trim().min(2, "Use at least 2 characters.").max(200),
  description: z.string().trim().max(4000),
});

function CreateProjectDialog({ open, onOpenChange, initialClient }: { open: boolean; onOpenChange: (o: boolean) => void; initialClient: string }) {
  const router = useRouter();
  const clients = useClients();
  const [clientId, setClientId] = useState(initialClient);
  const connections = useConnections({ ...(clientId ? { clientId } : {}) });
  const [connectionId, setConnectionId] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const usable = (connections.data ?? []).filter((c) => c.status === "connected");

  const create = useApiMutation(
    (v: { clientId: string; connectionId: string; name: string; description: string }, idem) =>
      run(api.POST("/api/v1/projects", { body: { client_id: v.clientId, connection_id: v.connectionId, name: v.name, description: v.description || null }, headers: { "Idempotency-Key": idem } })),
    { toastError: false, success: "Project created", invalidate: ["projects", "dashboard"], onSuccess: (p) => router.push(`/projects/${p.id}`) },
  );

  function submit(e: FormEvent) {
    e.preventDefault();
    const parsed = schema.safeParse({ clientId, connectionId, name, description });
    if (!parsed.success) {
      const m: Record<string, string> = {};
      for (const i of parsed.error.issues) m[String(i.path[0])] ??= i.message;
      setErrors(m);
      return;
    }
    setErrors({});
    create.mutate(parsed.data, {
      onError: (err) => {
        const f = fieldErrorMap(err);
        setErrors({ ...f, ...(f["client_id"] ? { clientId: f["client_id"] } : {}), ...(f["connection_id"] ? { connectionId: f["connection_id"] } : {}) });
      },
    });
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        onOpenChange(o);
        if (!o) create.reset();
      }}
      title="New project"
      description="A project turns one client requirement into a reviewed, tested Agentforce package for a specific Salesforce org."
      dismissible={!create.isPending}
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={create.isPending}>
            Cancel
          </Button>
          <Button type="submit" form="project-form" variant="primary" loading={create.isPending}>
            Create project
          </Button>
        </>
      }
    >
      <form id="project-form" onSubmit={submit} noValidate className="space-y-4">
        <Field label="Client" required error={errors["clientId"]}>
          {(p) => (
            <Select
              {...p}
              value={clientId}
              onChange={(e) => {
                setClientId(e.target.value);
                setConnectionId("");
              }}
            >
              <option value="">Select a client…</option>
              {(clients.data?.pages.flatMap((pg) => pg.items) ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field
          label="Salesforce connection"
          required
          error={errors["connectionId"]}
          hint={clientId && !connections.isPending && usable.length === 0 ? "This client has no connected Salesforce org. Connect one from the client page first." : "The org this project's package targets. Fixed for the life of the project."}
        >
          {(p) => (
            <Select {...p} value={connectionId} onChange={(e) => setConnectionId(e.target.value)} disabled={!clientId}>
              <option value="">Select a connection…</option>
              {usable.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label} — {c.org_type.replace("_", " ")}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Project name" required error={errors["name"]}>
          {(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />}
        </Field>
        <Field label="Description" error={errors["description"]}>
          {(p) => <Textarea {...p} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={4000} rows={3} />}
        </Field>
        <ApiErrorPanel error={create.error} title="Could not create the project" />
      </form>
    </Dialog>
  );
}

export function ProjectsView() {
  const { can } = useSession();
  const params = useSearchParams();
  const router = useRouter();
  const [open, setOpen] = useState(params.get("new") === "1");
  const [clientFilter, setClientFilter] = useState(params.get("client") ?? "");
  const [statusFilter, setStatusFilter] = useState<ProjectStatus | "">("");
  const clients = useClients();
  const q = useProjects({ ...(clientFilter ? { clientId: clientFilter } : {}), ...(statusFilter ? { status: statusFilter } : {}) });
  const clientName = useClientLookup();
  const conns = useConnectionLookup();
  const projects = useMemo(() => q.data?.pages.flatMap((p) => p.items) ?? [], [q.data]);
  const write = can("projects.write");

  return (
    <>
      <PageHeader
        title="Projects"
        description="Each project moves one requirement through design, generation, validation, testing and deployment."
        actions={
          write ? (
            <Button variant="primary" icon={<Plus aria-hidden className="h-4 w-4" />} onClick={() => setOpen(true)}>
              New project
            </Button>
          ) : undefined
        }
      />
      <Card>
        <div className="flex flex-wrap items-end gap-3 border-b border-line p-4">
          <div className="w-52">
            <label htmlFor="f-client" className="mb-1 block text-xs font-medium text-muted">
              Client
            </label>
            <Select id="f-client" value={clientFilter} onChange={(e) => setClientFilter(e.target.value)}>
              <option value="">All clients</option>
              {(clients.data?.pages.flatMap((pg) => pg.items) ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </div>
          <div className="w-52">
            <label htmlFor="f-status" className="mb-1 block text-xs font-medium text-muted">
              Status
            </label>
            <Select id="f-status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value as ProjectStatus | "")}>
              <option value="">All statuses</option>
              {[...PROJECT_STAGES, "failed" as const].map((s) => (
                <option key={s} value={s}>
                  {s.replace(/_/g, " ")}
                </option>
              ))}
            </Select>
          </div>
        </div>
        {q.isPending ? (
          <div className="p-5">
            <SkeletonBlock rows={4} label="Loading projects" />
          </div>
        ) : q.isError ? (
          <div className="p-5">
            <ApiErrorPanel error={q.error} title="Could not load projects" />
          </div>
        ) : projects.length === 0 ? (
          <EmptyState
            icon={<FolderKanban className="h-5 w-5" />}
            title={clientFilter || statusFilter ? "No projects match these filters" : "No projects yet"}
            description="Create a project to start turning a requirement into an Agentforce implementation package."
            action={
              write ? (
                <Button variant="primary" onClick={() => setOpen(true)}>
                  Create a project
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            <Table aria-label="Projects">
              <THead>
                <tr>
                  <TH>Project</TH>
                  <TH>Client</TH>
                  <TH className="max-sm:hidden">Target org</TH>
                  <TH>Status</TH>
                  <TH className="max-sm:hidden">API</TH>
                  <TH className="max-sm:hidden">Updated</TH>
                </tr>
              </THead>
              <tbody>
                {projects.map((p) => {
                  const conn = conns.get(p.connection_id);
                  return (
                    <TR key={p.id}>
                      <TD>
                        <Link href={`/projects/${p.id}`} className="font-medium text-accent-fg hover:underline">
                          {p.name}
                        </Link>
                      </TD>
                      <TD>
                        <Link href={`/clients/${p.client_id}`} className="hover:underline">
                          {clientName(p.client_id)}
                        </Link>
                      </TD>
                      <TD className="max-sm:hidden">
                        <span className="flex items-center gap-2">
                          {conn ? <EnvironmentBadge orgType={conn.org_type} size="sm" /> : null}
                          <span className="text-muted">{conns.label(p.connection_id)}</span>
                        </span>
                      </TD>
                      <TD>
                        <StatusBadge status={p.status} />
                      </TD>
                      <TD className="text-muted max-sm:hidden">{p.target_api_version}</TD>
                      <TD className="whitespace-nowrap text-muted max-sm:hidden">{formatRelative(p.updated_at)}</TD>
                    </TR>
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
      {open ? (
        <CreateProjectDialog
          open={open}
          onOpenChange={(o) => {
            setOpen(o);
            if (!o && params.get("new")) router.replace("/projects");
          }}
          initialClient={params.get("client") ?? ""}
        />
      ) : null}
    </>
  );
}

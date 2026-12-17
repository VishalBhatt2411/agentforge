"use client";

import { Activity, Building2, CheckSquare, Link2, Rocket } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { buttonClass } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageSkeleton } from "@/components/ui/skeleton";
import { DeploymentTable } from "@/features/deployments/deployment-table";
import { useSession } from "@/features/session/context";
import { useDashboard } from "@/lib/api/queries";
import { formatRelative, humanize } from "@/lib/format";
import { PROJECT_STAGES } from "@/lib/status";

function Kpi({ label, value, icon, href, tone }: { label: string; value: number; icon: ReactNode; href?: string; tone?: "warn" | "danger" }) {
  const body = (
    <Card className="h-full p-3 transition-shadow hover:shadow-md sm:p-4">
      <div className="flex items-start justify-between gap-2 text-muted">
        <span className="text-[13px] font-medium">{label}</span>
        <span aria-hidden>{icon}</span>
      </div>
      <p className={`mt-2 text-3xl font-semibold tabular-nums ${tone === "danger" && value > 0 ? "text-danger-fg" : tone === "warn" && value > 0 ? "text-warn-soft-ink" : "text-ink"}`}>{value}</p>
    </Card>
  );
  return href ? (
    <Link href={href} className="block rounded-lg">
      {body}
    </Link>
  ) : (
    body
  );
}

function CountList({ counts, order }: { counts: Record<string, number>; order?: readonly string[] }) {
  const keys = [...new Set([...(order ?? []), ...Object.keys(counts)])].filter((k) => (counts[k] ?? 0) > 0 || order?.includes(k));
  if (keys.length === 0) return <p className="text-[13px] text-muted">Nothing yet.</p>;
  return (
    <ul className="space-y-2">
      {keys.map((k) => (
        <li key={k} className="flex items-center justify-between gap-2">
          <StatusBadge status={k} />
          <span className="text-sm font-semibold tabular-nums">{counts[k] ?? 0}</span>
        </li>
      ))}
    </ul>
  );
}

export function DashboardView() {
  const { can, orgName } = useSession();
  const q = useDashboard(15_000);

  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ApiErrorPanel error={q.error} title="Could not load the dashboard" />;
  const d = q.data;

  return (
    <>
      <PageHeader
        title="Dashboard"
        description={`Overview of ${orgName}.`}
        badges={
          d.production_deployments_enabled ? (
            <Badge tone="danger" title="An Owner enabled production deployments in the tenant policy.">
              Production deployments enabled
            </Badge>
          ) : (
            <Badge tone="neutral" title="Production deployments are disabled by tenant policy.">
              Production deployments off
            </Badge>
          )
        }
        actions={
          can("projects.write") ? (
            <Link href="/projects?new=1" className={buttonClass("primary")}>
              New project
            </Link>
          ) : undefined
        }
      />

      <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        <Kpi label="Clients" value={d.clients} icon={<Building2 className="h-4 w-4" />} href="/clients" />
        <Kpi label="Salesforce connections" value={d.connections} icon={<Link2 className="h-4 w-4" />} href="/clients" />
        <Kpi label="Active jobs" value={d.jobs_active} icon={<Activity className="h-4 w-4" />} href="/jobs" />
        <Kpi label="Failed jobs (24h)" value={d.jobs_failed_24h} icon={<Rocket className="h-4 w-4" />} href="/jobs" tone="danger" />
      </div>

      {can("deployments.approve") ? (
        <Card className="mt-6">
          <CardHeader
            title="Awaiting my approval"
            description="Deployments requested by teammates that need an Owner or Admin decision."
            actions={
              <Link href="/approvals" className={buttonClass("secondary", "sm")}>
                Open approvals inbox
              </Link>
            }
          />
          {d.awaiting_my_approval.length === 0 ? (
            <EmptyState icon={<CheckSquare className="h-5 w-5" />} title="Nothing waiting for you" description="Pending deployment approvals will show up here." />
          ) : (
            <DeploymentTable rows={d.awaiting_my_approval} caption="Deployments awaiting my approval" />
          )}
        </Card>
      ) : null}

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader title="Deployments by status" />
          <CardBody>
            <CountList counts={d.deployments_by_status} order={["pending_approval", "approved", "deploying", "succeeded", "failed", "rejected"]} />
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Projects by status" />
          <CardBody>
            <CountList counts={d.projects_by_status} order={PROJECT_STAGES} />
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Recent activity" description={can("audit.read") ? undefined : "Visible to Owners and Admins."} />
          <CardBody>
            {d.recent_activity.length === 0 ? (
              <p className="text-[13px] text-muted">{can("audit.read") ? "No activity yet." : "Not available for your role."}</p>
            ) : (
              <ol className="space-y-3">
                {d.recent_activity.slice(0, 8).map((a) => (
                  <li key={a.id} className="text-[13px]">
                    <p className="font-medium text-ink">{humanize(a.event_type)}</p>
                    <p className="text-xs text-faint">{formatRelative(a.created_at)}</p>
                  </li>
                ))}
              </ol>
            )}
          </CardBody>
        </Card>
      </div>

      <Card className="mt-6">
        <CardHeader
          title="Recent deployments"
          actions={
            <Link href="/deployments" className={buttonClass("secondary", "sm")}>
              All deployments
            </Link>
          }
        />
        {d.recent_deployments.length === 0 ? (
          <EmptyState
            icon={<Rocket className="h-5 w-5" />}
            title="No deployments yet"
            description="Create a project, design and validate an agent, then request a deployment."
            action={
              can("projects.write") ? (
                <Link href="/projects?new=1" className={buttonClass("primary")}>
                  Create a project
                </Link>
              ) : undefined
            }
          />
        ) : (
          <DeploymentTable rows={d.recent_deployments} caption="Recent deployments" />
        )}
      </Card>
    </>
  );
}

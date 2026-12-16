"use client";

import { Check } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { EnvironmentBadge } from "@/components/EnvironmentBadge";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { Alert } from "@/components/ui/alert";
import { cn } from "@/components/ui/cn";
import { PageSkeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useClientLookup, useConnectionLookup } from "@/features/common/lookups";
import { useConnection, usePackages, useProject, useSpecs } from "@/lib/api/queries";
import type { Package, SpecSummary } from "@/lib/api/types";
import { humanize } from "@/lib/format";
import { PROJECT_STAGES } from "@/lib/status";
import { DeploymentsTab } from "./deployments-tab";
import { PackageTab } from "./package-tab";
import { RequirementsTab } from "./requirements-tab";
import { SpecTab } from "./spec-tab";
import { TestsTab } from "./tests-tab";
import { ValidationTab } from "./validation-tab";

const TABS = ["requirements", "spec", "package", "validation", "tests", "deployments"] as const;
type TabId = (typeof TABS)[number];
const isTab = (v: string | null): v is TabId => v !== null && (TABS as readonly string[]).includes(v);

const NEXT_STEP: Record<string, { tab: TabId; text: string }> = {
  draft: { tab: "requirements", text: "Add a requirement and analyze it." },
  in_design: { tab: "spec", text: "Review and edit the agent spec, then approve it." },
  design_approved: { tab: "package", text: "Generate the Salesforce package from the approved spec." },
  generated: { tab: "validation", text: "Validate the generated package." },
  validated: { tab: "tests", text: "Generate and run agent tests in a non-production org." },
  tested: { tab: "deployments", text: "Request a deployment of the tested package." },
  pending_approval: { tab: "deployments", text: "A deployment is waiting for an approver." },
  deployed: { tab: "deployments", text: "Deployed. Review the deployment record." },
  failed: { tab: "deployments", text: "The last stage failed. Review the details and re-run it." },
};

function Stepper({ status }: { status: string }) {
  const idx = (PROJECT_STAGES as readonly string[]).indexOf(status);
  return (
    <ol aria-label="Pipeline progress" className="mb-6 grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-8">
      {PROJECT_STAGES.map((s, i) => {
        const done = idx > i || status === "deployed";
        const current = idx === i && status !== "deployed";
        return (
          <li
            key={s}
            aria-current={current ? "step" : undefined}
            className={cn(
              "flex items-center gap-2 rounded-md border px-2.5 py-2 text-xs font-medium",
              done && "border-transparent bg-ok-soft text-ok-soft-ink",
              current && "border-accent bg-accent-soft text-accent-soft-ink",
              !done && !current && "border-line bg-surface text-faint",
            )}
          >
            <span aria-hidden className="flex h-4 w-4 shrink-0 items-center justify-center">
              {done ? <Check className="h-3.5 w-3.5" /> : <span className={cn("h-2 w-2 rounded-full", current ? "bg-accent" : "bg-line-strong")} />}
            </span>
            <span>{humanize(s)}</span>
            <span className="sr-only">{done ? " (done)" : current ? " (current)" : " (upcoming)"}</span>
          </li>
        );
      })}
    </ol>
  );
}

/** Pick the spec the rest of the pipeline works on: the approved one, else the newest revision. */
export function pickCurrentSpec(specs: SpecSummary[]): SpecSummary | undefined {
  const sorted = [...specs].sort((a, b) => b.version - a.version);
  return sorted.find((s) => s.status === "approved") ?? sorted[0];
}

export function pickCurrentPackage(pkgs: Package[]): Package | undefined {
  const sorted = [...pkgs].sort((a, b) => b.created_at.localeCompare(a.created_at));
  return sorted.find((p) => p.status !== "superseded") ?? sorted[0];
}

export function ProjectWorkspace({ projectId }: { projectId: string }) {
  const router = useRouter();
  const params = useSearchParams();
  const project = useProject(projectId);
  const specs = useSpecs(projectId);
  const packages = usePackages(projectId);
  const connection = useConnection(project.data?.connection_id);
  const clientName = useClientLookup();
  const conns = useConnectionLookup();
  const tabParam = params.get("tab");
  const tab: TabId = isTab(tabParam) ? tabParam : (NEXT_STEP[project.data?.status ?? "draft"]?.tab ?? "requirements");

  const currentSpec = useMemo(() => pickCurrentSpec(specs.data ?? []), [specs.data]);
  const currentPackage = useMemo(() => pickCurrentPackage(packages.data ?? []), [packages.data]);

  if (project.isPending) return <PageSkeleton />;
  if (project.isError) return <ApiErrorPanel error={project.error} title="Could not load the project" />;
  const p = project.data;
  const next = NEXT_STEP[p.status];

  function setTab(t: string) {
    const sp = new URLSearchParams(params.toString());
    sp.set("tab", t);
    router.replace(`/projects/${projectId}?${sp.toString()}`, { scroll: false });
  }

  return (
    <>
      <PageHeader
        title={p.name}
        description={p.description ?? undefined}
        crumbs={[{ label: "Projects", href: "/projects" }, { label: p.name }]}
        badges={
          <>
            <StatusBadge status={p.status} />
            {connection.data ? <EnvironmentBadge orgType={connection.data.org_type} /> : null}
          </>
        }
        actions={
          <p className="text-[13px] text-muted">
            <Link href={`/clients/${p.client_id}`} className="font-medium text-accent hover:underline">
              {clientName(p.client_id)}
            </Link>{" "}
            · {conns.label(p.connection_id)} · API {p.target_api_version}
          </p>
        }
      />
      <Stepper status={p.status} />
      {next ? (
        <Alert tone={p.status === "failed" ? "danger" : "info"} className="mb-6">
          <span className="font-medium">Next:</span> {next.text}{" "}
          {tab !== next.tab ? (
            <button type="button" className="font-medium underline underline-offset-2" onClick={() => setTab(next.tab)}>
              Go to {next.tab}
            </button>
          ) : null}
        </Alert>
      ) : null}

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList aria-label="Project pipeline">
          <TabsTrigger value="requirements">1 · Requirements</TabsTrigger>
          <TabsTrigger value="spec">2 · Spec</TabsTrigger>
          <TabsTrigger value="package">3 · Package</TabsTrigger>
          <TabsTrigger value="validation">4 · Validation</TabsTrigger>
          <TabsTrigger value="tests">5 · Tests</TabsTrigger>
          <TabsTrigger value="deployments">6 · Deployments</TabsTrigger>
        </TabsList>
        <TabsContent value="requirements">
          <RequirementsTab project={p} onOpenSpec={() => setTab("spec")} />
        </TabsContent>
        <TabsContent value="spec">
          <SpecTab project={p} specs={specs.data ?? []} loading={specs.isPending} onOpenPackage={() => setTab("package")} />
        </TabsContent>
        <TabsContent value="package">
          <PackageTab project={p} currentSpec={currentSpec} packages={packages.data ?? []} loading={packages.isPending} />
        </TabsContent>
        <TabsContent value="validation">
          <ValidationTab project={p} pkg={currentPackage} />
        </TabsContent>
        <TabsContent value="tests">
          <TestsTab project={p} pkg={currentPackage} />
        </TabsContent>
        <TabsContent value="deployments">
          <DeploymentsTab project={p} pkg={currentPackage} />
        </TabsContent>
      </Tabs>
    </>
  );
}

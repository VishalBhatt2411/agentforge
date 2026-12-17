"use client";

import { ChevronDown, ChevronRight, Download, FileCode, Folder, PackagePlus } from "lucide-react";
import dynamic from "next/dynamic";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { ChecksumView } from "@/components/ChecksumView";
import { JobProgress } from "@/components/JobProgress";
import { StatusBadge } from "@/components/StatusBadge";
import { Alert } from "@/components/ui/alert";
import { ScrollRegion } from "@/components/ui/scroll-region";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader, Facts } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton, SkeletonBlock } from "@/components/ui/skeleton";
import { cn } from "@/components/ui/cn";
import { useSession } from "@/features/session/context";
import { api, assertOk, proxyFetch, run } from "@/lib/api/client";
import { orgKey, useApiMutation, useInvalidate, useTrackJob } from "@/lib/api/hooks";
import { useGenerationRuns } from "@/lib/api/queries";
import type { Package, Project, SpecSummary } from "@/lib/api/types";
import { formatBytes, formatDateTime, formatRelative, shortChecksum } from "@/lib/format";
import { asRecord, asRecordArray, asString, asNumber, previewValue } from "@/lib/narrow";

const CodeViewer = dynamic(() => import("./code-viewer"), { ssr: false, loading: () => <Skeleton className="h-48 w-full" /> });

const fileSchema = z.object({ path: z.string(), content: z.string(), sha256: z.string(), size: z.number() });

interface ManifestFile {
  path: string;
  kind: string;
  sha256: string;
  size: number;
}

function manifestFiles(pkg: Package): ManifestFile[] {
  return asRecordArray(asRecord(pkg.manifest)["files"]).flatMap((f) => {
    const path = asString(f["path"]);
    return path ? [{ path, kind: asString(f["kind"]) ?? "file", sha256: asString(f["sha256"]) ?? "", size: asNumber(f["size"]) ?? 0 }] : [];
  });
}

interface TreeNode {
  name: string;
  path: string;
  children: Map<string, TreeNode>;
  file?: ManifestFile;
}

function buildTree(files: ManifestFile[]): TreeNode {
  const root: TreeNode = { name: "", path: "", children: new Map() };
  for (const f of files) {
    let node = root;
    const parts = f.path.split("/");
    parts.forEach((part, i) => {
      const path = parts.slice(0, i + 1).join("/");
      let child = node.children.get(part);
      if (!child) {
        child = { name: part, path, children: new Map() };
        node.children.set(part, child);
      }
      if (i === parts.length - 1) child.file = f;
      node = child;
    });
  }
  return root;
}

function TreeView({ node, selected, onSelect, depth = 0 }: { node: TreeNode; selected: string | null; onSelect: (p: string) => void; depth?: number }) {
  const [open, setOpen] = useState(depth < 2);
  const kids = [...node.children.values()].sort((a, b) => Number(Boolean(a.file) && a.children.size === 0) - Number(Boolean(b.file) && b.children.size === 0) || a.name.localeCompare(b.name));
  if (depth === 0) {
    return (
      <ul role="tree" aria-label="Package files" className="space-y-0.5">
        {kids.map((k) => (
          <TreeView key={k.path} node={k} selected={selected} onSelect={onSelect} depth={1} />
        ))}
      </ul>
    );
  }
  if (node.file && node.children.size === 0) {
    return (
      <li role="treeitem" aria-selected={selected === node.path}>
        <button
          type="button"
          onClick={() => onSelect(node.path)}
          style={{ paddingLeft: `${depth * 12}px` }}
          className={cn("flex w-full items-center gap-1.5 rounded px-2 py-1 text-left text-[13px] hover:bg-subtle", selected === node.path && "bg-accent-soft text-accent-soft-ink")}
        >
          <FileCode aria-hidden className="h-3.5 w-3.5 shrink-0 text-muted" />
          <span className="truncate font-mono text-xs">{node.name}</span>
        </button>
      </li>
    );
  }
  return (
    <li role="treeitem" aria-expanded={open} aria-selected={false}>
      <button type="button" onClick={() => setOpen((o) => !o)} style={{ paddingLeft: `${depth * 12 - 8}px` }} className="flex w-full items-center gap-1 rounded px-2 py-1 text-left text-[13px] hover:bg-subtle">
        {open ? <ChevronDown aria-hidden className="h-3.5 w-3.5 shrink-0" /> : <ChevronRight aria-hidden className="h-3.5 w-3.5 shrink-0" />}
        <Folder aria-hidden className="h-3.5 w-3.5 shrink-0 text-muted" />
        <span className="truncate font-mono text-xs">{node.name}</span>
      </button>
      {open ? (
        <ul role="group" className="space-y-0.5">
          {kids.map((k) => (
            <TreeView key={k.path} node={k} selected={selected} onSelect={onSelect} depth={depth + 1} />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

function FileViewer({ pkg, path }: { pkg: Package; path: string }) {
  const { orgId } = useSession();
  const q = useQuery({
    queryKey: orgKey(orgId, "package-file", pkg.id, path),
    staleTime: Infinity, // package contents are immutable
    queryFn: async () => {
      const encoded = path.split("/").map(encodeURIComponent).join("/");
      const res = await assertOk(await proxyFetch(`/packages/${encodeURIComponent(pkg.id)}/files/${encoded}`));
      return fileSchema.parse(await res.json());
    },
  });
  if (q.isPending) return <Skeleton className="h-48 w-full" />;
  if (q.isError) return <ApiErrorPanel error={q.error} title="Could not load the file" />;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
        <code className="font-mono text-ink">{q.data.path}</code>
        <span>{formatBytes(q.data.size)}</span>
        <span>
          sha256 <code title={q.data.sha256}>{shortChecksum(q.data.sha256, 16)}…</code>
        </span>
      </div>
      <CodeViewer path={q.data.path} content={q.data.content} />
    </div>
  );
}

function DownloadButton({ pkg }: { pkg: Package }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  async function download() {
    setBusy(true);
    setErr(null);
    try {
      const res = await assertOk(await proxyFetch(`/packages/${encodeURIComponent(pkg.id)}/download`));
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `package-${pkg.checksum.slice(0, 12)}.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Button size="sm" icon={<Download aria-hidden className="h-3.5 w-3.5" />} loading={busy} onClick={() => void download()}>
        Download ZIP
      </Button>
      {err ? <ApiErrorPanel error={err} title="Download failed" className="w-full" /> : null}
    </>
  );
}

function PackageDetail({ pkg }: { pkg: Package }) {
  const files = useMemo(() => manifestFiles(pkg), [pkg]);
  const tree = useMemo(() => buildTree(files), [files]);
  const [selected, setSelected] = useState<string | null>(files[0]?.path ?? null);
  const templates = asRecord(pkg.template_set);

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title="Package"
          description={`Generated ${formatDateTime(pkg.created_at)} · ${files.length} files · ${formatBytes(pkg.size_bytes)} · API ${pkg.api_version}`}
          actions={
            <>
              <StatusBadge status={pkg.status} />
              <DownloadButton pkg={pkg} />
            </>
          }
        />
        <CardBody className="space-y-4">
          <div>
            <p className="mb-1.5 text-xs font-medium uppercase tracking-wide text-faint">Package checksum (SHA-256)</p>
            <ChecksumView checksum={pkg.checksum} variant="block" />
            <p className="mt-1.5 text-xs text-muted">Approvals and deployments are bound to this exact value. If a single byte changes, the checksum changes and any approval is void.</p>
          </div>
          {pkg.unverified_templates ? (
            <Alert tone="warning" title="Unverified templates (ADR-0010)">
              Parts of this package were rendered from templates whose Agent Script / metadata syntax has not yet been verified against Salesforce. The package cannot be deployed until CLI
              validation (<code>sf agent validate</code> / deploy validate) passes for it in a real, eligible org.
            </Alert>
          ) : null}
          {pkg.status === "superseded" ? <Alert tone="info">A newer package was generated; this one can no longer be deployed.</Alert> : null}
          <Facts
            items={[
              { label: "Package ID", value: <code className="font-mono text-xs">{pkg.id}</code> },
              { label: "Spec", value: <code className="font-mono text-xs">{pkg.spec_id}</code> },
              {
                label: "Templates",
                value: Object.keys(templates).length ? (
                  <ul className="space-y-0.5 text-[13px]">
                    {Object.entries(templates).map(([k, v]) => (
                      <li key={k}>
                        <code className="font-mono text-xs">{k}</code>: {previewValue(v, 80)}
                      </li>
                    ))}
                  </ul>
                ) : (
                  "—"
                ),
              },
            ]}
          />
        </CardBody>
      </Card>

      <Card>
        <CardHeader as="h3" title="Files" description="Rendered deterministically from versioned templates; the LLM never writes metadata." />
        <div className="grid min-h-64 gap-0 md:grid-cols-[minmax(0,18rem)_1fr]">
          <ScrollRegion label="Package file tree" className="max-h-[32rem] overflow-auto border-b border-line p-2 md:border-b-0 md:border-r">
            <TreeView node={tree} selected={selected} onSelect={setSelected} />
          </ScrollRegion>
          <div className="min-w-0 p-4">{selected ? <FileViewer key={selected} pkg={pkg} path={selected} /> : <p className="text-sm text-muted">Select a file.</p>}</div>
        </div>
      </Card>

      <Card>
        <CardHeader as="h3" title="Manifest" />
        <ScrollRegion label="Package manifest" className="overflow-x-auto">
          <table className="w-full text-left text-[13px]">
            <caption className="sr-only">Package manifest</caption>
            <thead className="border-b border-line bg-subtle/60 text-xs uppercase tracking-wide text-muted">
              <tr>
                <th scope="col" className="px-4 py-2">Path</th>
                <th scope="col" className="px-4 py-2">Kind</th>
                <th scope="col" className="px-4 py-2">Size</th>
                <th scope="col" className="px-4 py-2">SHA-256</th>
              </tr>
            </thead>
            <tbody>
              {files.map((f) => (
                <tr key={f.path} className="border-b border-line last:border-0">
                  <td className="px-4 py-2 font-mono text-xs">{f.path}</td>
                  <td className="px-4 py-2"><Badge>{f.kind}</Badge></td>
                  <td className="px-4 py-2 text-muted">{formatBytes(f.size)}</td>
                  <td className="px-4 py-2 font-mono text-xs text-muted" title={f.sha256}>{shortChecksum(f.sha256, 16)}…</td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollRegion>
      </Card>
    </div>
  );
}

export function PackageTab({ project, currentSpec, packages, loading }: { project: Project; currentSpec: SpecSummary | undefined; packages: Package[]; loading: boolean }) {
  const { can } = useSession();
  const invalidate = useInvalidate();
  const track = useTrackJob();
  const [jobId, setJobId] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const runs = useGenerationRuns(project.id);
  const sorted = useMemo(() => [...packages].sort((a, b) => b.created_at.localeCompare(a.created_at)), [packages]);
  const active = sorted.find((p) => p.id === selected) ?? sorted.find((p) => p.status !== "superseded") ?? sorted[0];
  const approved = currentSpec?.status === "approved";

  const generate = useApiMutation(
    (specId: string, idem) => run(api.POST("/api/v1/projects/{project_id}/generate", { params: { path: { project_id: project.id } }, body: { spec_id: specId }, headers: { "Idempotency-Key": idem } })),
    {
      toastError: false,
      onSuccess: (r) => {
        if (r.job_id) {
          setJobId(r.job_id);
          track({ id: r.job_id, job_type: "generation.generate_artifacts" }, "Generate package", `/projects/${project.id}?tab=package`);
        }
        void invalidate("generation-runs", project.id);
        void invalidate("dashboard");
      },
    },
  );

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title="Generate package"
          description="Renders the approved spec into a Salesforce DX package using versioned, sandboxed templates, then computes its checksum."
          actions={
            can("generate.run") ? (
              <Button variant="primary" icon={<PackagePlus aria-hidden className="h-4 w-4" />} disabled={!approved || !currentSpec} loading={generate.isPending} onClick={() => currentSpec && generate.mutate(currentSpec.id)}>
                Generate package
              </Button>
            ) : undefined
          }
        />
        <CardBody className="space-y-3">
          {!currentSpec ? <Alert tone="info">There is no agent spec yet. Create and approve one first.</Alert> : null}
          {currentSpec && !approved ? <Alert tone="warning">Spec v{currentSpec.version} is <strong>{currentSpec.status.replace("_", " ")}</strong>. Only an approved spec can be generated into a package.</Alert> : null}
          {approved && currentSpec ? <p className="text-[13px] text-muted">Generating from approved spec <strong>v{currentSpec.version}</strong>.</p> : null}
          <ApiErrorPanel error={generate.error} title="Could not start generation" />
          {jobId ? (
            <JobProgress
              jobId={jobId}
              label="Package generation"
              onFinished={() => {
                void invalidate("packages", project.id);
                void invalidate("generation-runs", project.id);
                void invalidate("project", project.id);
              }}
            />
          ) : null}
          {(runs.data ?? []).some((r) => r.status === "failed") ? (
            <details className="text-[13px]">
              <summary className="cursor-pointer font-medium text-danger-fg">Recent failed generation runs</summary>
              <ul className="mt-2 space-y-1">
                {(runs.data ?? []).filter((r) => r.status === "failed").slice(0, 3).map((r) => (
                  <li key={r.id} className="rounded border border-line p-2">
                    {formatRelative(r.created_at)}: {previewValue(asRecord(r.error)["message"] ?? r.error, 200)}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </CardBody>
      </Card>

      {loading ? <SkeletonBlock rows={3} label="Loading packages" /> : null}
      {!loading && sorted.length === 0 ? (
        <Card>
          <EmptyState
            title="No package generated yet"
            description={
              currentSpec?.status === "approved"
                ? `Spec v${currentSpec.version} is approved. ${can("generate.run") ? "Use Generate package above" : "Ask an Architect, Developer or QA to generate the package"}; files, manifest and checksum will appear here.`
                : "Approve the spec first, then generate the package. Files, manifest and checksum appear here."
            }
          />
        </Card>
      ) : null}
      {sorted.length > 1 ? (
        <nav aria-label="Package versions" className="flex flex-wrap gap-2">
          {sorted.map((p, i) => (
            <button
              key={p.id}
              type="button"
              aria-current={active?.id === p.id ? "true" : undefined}
              onClick={() => setSelected(p.id)}
              className={cn("flex items-center gap-2 rounded-md border px-3 py-1.5 text-[13px]", active?.id === p.id ? "border-accent bg-accent-soft text-accent-soft-ink" : "border-line bg-surface hover:bg-subtle")}
            >
              <span>#{sorted.length - i}</span>
              <code className="font-mono text-xs">{shortChecksum(p.checksum, 8)}</code>
              <StatusBadge status={p.status} />
            </button>
          ))}
        </nav>
      ) : null}
      {active ? <PackageDetail key={active.id} pkg={active} /> : null}
    </div>
  );
}

"use client";

import { FileUp, Sparkles } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { z } from "zod";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { JobProgress } from "@/components/JobProgress";
import { StatusBadge } from "@/components/StatusBadge";
import { Alert } from "@/components/ui/alert";
import { ScrollRegion } from "@/components/ui/scroll-region";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Field, Textarea } from "@/components/ui/form";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { cn } from "@/components/ui/cn";
import { useSession } from "@/features/session/context";
import { api, assertOk, proxyFetch, run } from "@/lib/api/client";
import { isApiError, toApiError } from "@/lib/api/errors";
import { useApiMutation, useInvalidate, useTrackJob } from "@/lib/api/hooks";
import { useRequirement, useRequirements } from "@/lib/api/queries";
import type { Project, Requirement } from "@/lib/api/types";
import { formatBytes, formatDateTime, formatRelative } from "@/lib/format";
import { isRecord } from "@/lib/narrow";
import { AnalysisView } from "./analysis-view";

const MAX_UPLOAD = 5 * 1024 * 1024;
const ALLOWED_EXT = [".txt", ".md", ".markdown", ".docx"];
const textSchema = z.string().trim().min(20, "Describe the requirement in at least 20 characters.").max(200_000, "At most 200,000 characters.");

function AddRequirement({ projectId, onAdded }: { projectId: string; onAdded: (r: Requirement) => void }) {
  const { can } = useSession();
  const [text, setText] = useState("");
  const [textError, setTextError] = useState<string | undefined>();
  const [fileError, setFileError] = useState<string | undefined>();
  const [uploading, setUploading] = useState(false);
  const [uploadErr, setUploadErr] = useState<unknown>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const invalidate = useInvalidate();

  const add = useApiMutation(
    (content: string, idem) => run(api.POST("/api/v1/projects/{project_id}/requirements", { params: { path: { project_id: projectId } }, body: { content }, headers: { "Idempotency-Key": idem } })),
    {
      toastError: false,
      success: "Requirement added",
      invalidate: [["requirements", projectId]],
      onSuccess: (r) => {
        setText("");
        onAdded(r);
      },
    },
  );

  function submit(e: FormEvent) {
    e.preventDefault();
    const parsed = textSchema.safeParse(text);
    if (!parsed.success) {
      setTextError(parsed.error.issues[0]?.message);
      return;
    }
    setTextError(undefined);
    add.mutate(parsed.data);
  }

  async function upload(file: File) {
    setFileError(undefined);
    setUploadErr(null);
    const lower = file.name.toLowerCase();
    if (!ALLOWED_EXT.some((x) => lower.endsWith(x))) return setFileError("Supported formats: .txt, .md, .docx.");
    if (file.size > MAX_UPLOAD) return setFileError(`The file is ${formatBytes(file.size)}; the limit is 5 MB.`);
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await assertOk(await proxyFetch(`/projects/${encodeURIComponent(projectId)}/requirements/upload`, { method: "POST", body: fd }));
      const json: unknown = await res.json();
      const id = isRecord(json) && typeof json["id"] === "string" ? json["id"] : null;
      await invalidate("requirements", projectId);
      if (id) {
        const created = await run(api.GET("/api/v1/requirements/{requirement_id}", { params: { path: { requirement_id: id } } }));
        onAdded(created);
      }
    } catch (e) {
      setUploadErr(toApiError(e));
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  if (!can("projects.write")) return null;
  return (
    <Card>
      <CardHeader title="Add a requirement" description="Each addition creates a new immutable version. Documents are treated as untrusted data." />
      <CardBody className="space-y-5">
        <form onSubmit={submit} noValidate className="space-y-3">
          <Field label="Requirement text (plain text or Markdown)" error={textError} hint={`${text.length.toLocaleString()} / 200,000 characters`}>
            {(p) => <Textarea {...p} rows={7} value={text} onChange={(e) => setText(e.target.value)} placeholder="As a sales rep I want the agent to summarise an Opportunity and create a follow-up Task after I confirm…" />}
          </Field>
          <Button type="submit" variant="primary" loading={add.isPending}>
            Add requirement
          </Button>
          <ApiErrorPanel error={add.error} title="Could not add the requirement" />
        </form>
        <div className="border-t border-line pt-4">
          <Field label="…or upload a document" error={fileError} hint="Plain text, Markdown or Word (.docx), up to 5 MB.">
            {(p) => (
              <input
                {...p}
                ref={fileRef}
                type="file"
                accept={ALLOWED_EXT.join(",")}
                disabled={uploading}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void upload(f);
                }}
                className="block w-full text-sm text-muted file:mr-3 file:rounded-md file:border file:border-line-strong file:bg-surface file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-ink hover:file:bg-subtle"
              />
            )}
          </Field>
          {uploading ? <p role="status" className="mt-2 flex items-center gap-2 text-[13px] text-muted"><FileUp aria-hidden className="h-4 w-4" /> Uploading and extracting text…</p> : null}
          <ApiErrorPanel error={uploadErr} title="Upload failed" className="mt-3" />
        </div>
      </CardBody>
    </Card>
  );
}

/** The API stores ``{provider, model, prompt, edited, warnings, document}``; the editable/displayable part is ``document``. */
function analysisDocument(analysis: Record<string, unknown> | null | undefined): Record<string, unknown> {
  const doc = analysis?.["document"];
  return typeof doc === "object" && doc !== null && !Array.isArray(doc) ? (doc as Record<string, unknown>) : {};
}

function EditAnalysisDialog({ requirement, open, onOpenChange }: { requirement: Requirement; open: boolean; onOpenChange: (o: boolean) => void }) {
  const [raw, setRaw] = useState(() => JSON.stringify(analysisDocument(requirement.analysis), null, 2));
  const [parseError, setParseError] = useState<string | undefined>();
  const save = useApiMutation(
    (analysis: Record<string, unknown>, idem) =>
      run(api.PUT("/api/v1/requirements/{requirement_id}/analysis", { params: { path: { requirement_id: requirement.id } }, body: analysis, headers: { "Idempotency-Key": idem } })),
    { toastError: false, success: "Analysis updated", invalidate: [["requirement", requirement.id], ["requirements", requirement.project_id]], onSuccess: () => onOpenChange(false) },
  );

  function submit() {
    try {
      const v: unknown = JSON.parse(raw);
      if (!isRecord(v)) return setParseError("The analysis must be a JSON object.");
      setParseError(undefined);
      save.mutate(v);
    } catch (e) {
      setParseError(e instanceof Error ? e.message : "Invalid JSON.");
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        onOpenChange(o);
        if (!o) save.reset();
      }}
      size="lg"
      title="Edit analysis"
      description="Resolve ambiguities or correct the extracted structure. The server validates it against the RequirementDoc schema and marks it as human-edited."
      dismissible={!save.isPending}
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={save.isPending}>
            Cancel
          </Button>
          <Button variant="primary" loading={save.isPending} onClick={submit}>
            Save analysis
          </Button>
        </>
      }
    >
      <Field label="Analysis (JSON)" error={parseError}>
        {(p) => <Textarea {...p} rows={18} spellCheck={false} className="font-mono sm:text-xs" value={raw} onChange={(e) => setRaw(e.target.value)} />}
      </Field>
      <ApiErrorPanel error={save.error} title="The analysis was rejected" showFieldErrors />
    </Dialog>
  );
}

function RequirementDetail({ id, project, onOpenSpec }: { id: string; project: Project; onOpenSpec: () => void }) {
  const { can } = useSession();
  const invalidate = useInvalidate();
  const track = useTrackJob();
  const [analyzeJob, setAnalyzeJob] = useState<string | null>(null);
  const [specJob, setSpecJob] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const req = useRequirement(id);

  const analyze = useApiMutation(
    (force: boolean, idem) =>
      run(api.POST("/api/v1/requirements/{requirement_id}/analyze", { params: { path: { requirement_id: id }, query: { force } }, headers: { "Idempotency-Key": idem } })),
    {
      toastError: false,
      onSuccess: (job) => {
        setAnalyzeJob(job.id);
        track(job, "Analyze requirement", `/projects/${project.id}?tab=requirements`);
        void invalidate("dashboard");
      },
    },
  );
  const genSpec = useApiMutation(
    (_: void, idem) => run(api.POST("/api/v1/projects/{project_id}/specs/generate", { params: { path: { project_id: project.id } }, body: { requirement_id: id }, headers: { "Idempotency-Key": idem } })),
    {
      toastError: false,
      onSuccess: (job) => {
        setSpecJob(job.id);
        track(job, "Generate agent spec", `/projects/${project.id}?tab=spec`);
        void invalidate("dashboard");
      },
    },
  );

  if (req.isPending) return <SkeletonBlock rows={4} label="Loading requirement" />;
  if (req.isError) return <ApiErrorPanel error={req.error} title="Could not load the requirement" />;
  const r = req.data;
  const analyzed = r.status === "analyzed" && r.analysis !== null;
  const editsConflict = isApiError(analyze.error) && analyze.error.code === "ANALYSIS_HAS_EDITS";

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          title={`Requirement v${r.version}`}
          description={`${r.source === "upload" ? `Uploaded: ${r.filename ?? "document"}` : "Entered as text"} · ${formatDateTime(r.created_at)}`}
          actions={
            <>
              <StatusBadge status={r.status} />
              {can("generate.run") ? (
                <Button size="sm" variant={analyzed ? "secondary" : "primary"} icon={<Sparkles aria-hidden className="h-3.5 w-3.5" />} loading={analyze.isPending} onClick={() => analyze.mutate(false)}>
                  {analyzed ? "Re-analyze" : "Analyze"}
                </Button>
              ) : null}
            </>
          }
        />
        <CardBody className="space-y-3">
          <details>
            <summary className="cursor-pointer text-[13px] font-medium text-accent-fg">Show source text</summary>
            <ScrollRegion as="pre" label="Requirement source text" className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-md bg-code p-3 font-sans text-[13px] leading-relaxed text-ink">{r.content}</ScrollRegion>
          </details>
          {editsConflict ? (
            <Alert tone="warning" title="This analysis has human edits">
              Re-analyzing replaces them.
              <div className="mt-2">
                <Button size="sm" variant="danger-outline" onClick={() => analyze.mutate(true)} loading={analyze.isPending}>
                  Re-analyze and discard edits
                </Button>
              </div>
            </Alert>
          ) : (
            <ApiErrorPanel error={analyze.error} title="Could not start the analysis" />
          )}
          {analyzeJob ? (
            <JobProgress
              jobId={analyzeJob}
              label="Requirement analysis"
              onFinished={() => {
                void invalidate("requirement", id);
                void invalidate("requirements", project.id);
              }}
            />
          ) : null}
        </CardBody>
      </Card>

      {analyzed && r.analysis ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-[15px] font-semibold">Structured analysis</h3>
            <div className="flex flex-wrap gap-2">
              {can("specs.edit") ? (
                <Button size="sm" onClick={() => setEditing(true)}>
                  Edit analysis
                </Button>
              ) : null}
              {can("generate.run") ? (
                <Button size="sm" variant="primary" loading={genSpec.isPending} onClick={() => genSpec.mutate()}>
                  Generate agent spec
                </Button>
              ) : null}
            </div>
          </div>
          <ApiErrorPanel error={genSpec.error} title="Could not generate the spec" />
          {specJob ? (
            <JobProgress
              jobId={specJob}
              label="Spec generation"
              onFinished={(job) => {
                void invalidate("specs", project.id);
                void invalidate("project", project.id);
                if (job.status === "completed") onOpenSpec();
              }}
            />
          ) : null}
          <AnalysisView analysis={analysisDocument(r.analysis)} />
          {editing ? <EditAnalysisDialog requirement={r} open={editing} onOpenChange={setEditing} /> : null}
        </>
      ) : (
        <Alert tone="info">Run “Analyze” to extract topics, actions, rules and open questions from this requirement. Analysis runs as a background job.</Alert>
      )}
    </div>
  );
}

export function RequirementsTab({ project, onOpenSpec }: { project: Project; onOpenSpec: () => void }) {
  const list = useRequirements(project.id);
  const [selected, setSelected] = useState<string | null>(null);
  const items = [...(list.data ?? [])].sort((a, b) => b.version - a.version);
  const activeId = selected ?? items[0]?.id ?? null;

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,22rem)_1fr]">
      <div className="space-y-4">
        <AddRequirement projectId={project.id} onAdded={(r) => setSelected(r.id)} />
        <Card>
          <CardHeader title="Versions" as="h3" />
          {list.isPending ? (
            <div className="p-4">
              <SkeletonBlock rows={2} label="Loading requirements" />
            </div>
          ) : list.isError ? (
            <div className="p-4">
              <ApiErrorPanel error={list.error} />
            </div>
          ) : items.length === 0 ? (
            <EmptyState title="No requirements yet" description="Add text or upload a document to get started." />
          ) : (
            <ul>
              {items.map((r) => (
                <li key={r.id} className="border-b border-line last:border-0">
                  <button
                    type="button"
                    aria-current={r.id === activeId ? "true" : undefined}
                    onClick={() => setSelected(r.id)}
                    className={cn("block w-full px-4 py-3 text-left hover:bg-subtle/60", r.id === activeId && "bg-accent-soft/60")}
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium">v{r.version}</span>
                      <StatusBadge status={r.status} />
                    </span>
                    <span className="mt-0.5 block truncate text-[13px] text-muted">{r.filename ?? r.preview}</span>
                    <span className="text-xs text-faint">{formatRelative(r.created_at)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <div className="min-w-0">
        {activeId ? <RequirementDetail key={activeId} id={activeId} project={project} onOpenSpec={onOpenSpec} /> : <Alert tone="info">Add a requirement to begin.</Alert>}
      </div>
    </div>
  );
}

"use client";

import { CheckCircle2, Copy, Lock, MessageSquareWarning, Save, Send } from "lucide-react";
import { useMemo, useState } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { StatusBadge } from "@/components/StatusBadge";
import { Alert } from "@/components/ui/alert";
import { ScrollRegion } from "@/components/ui/scroll-region";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Select } from "@/components/ui/form";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { cn } from "@/components/ui/cn";
import { useSession } from "@/features/session/context";
import { api, run } from "@/lib/api/client";
import { fieldErrorMap, isApiError } from "@/lib/api/errors";
import { useApiMutation } from "@/lib/api/hooks";
import { useSpec } from "@/lib/api/queries";
import type { Project, Spec, SpecSummary } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { SpecEditor } from "./spec-editor";
import { diffSpecs, parseSpec, validateSpec, type SpecDraft } from "./spec-model";

function FindingsPanel({ spec }: { spec: Spec }) {
  const groups = [
    { key: "error", title: "Errors (block approval)", tone: "danger" as const },
    { key: "warning", title: "Warnings", tone: "warning" as const },
    { key: "info", title: "Notes", tone: "info" as const },
  ];
  return (
    <Card>
      <CardHeader
        as="h3"
        title="Design rule findings"
        description="Deterministic rules decide whether this spec may be approved. They run on every save."
        actions={
          spec.status === "approved" ? (
            <Badge tone="success">Approved</Badge>
          ) : spec.approvable ? (
            <Badge tone="success">Approvable</Badge>
          ) : (
            <Badge tone="danger">Not approvable yet</Badge>
          )
        }
      />
      <CardBody className="space-y-4">
        {spec.findings.length === 0 ? <p className="text-sm text-muted">No findings.</p> : null}
        {groups.map((g) => {
          const items = spec.findings.filter((f) => f.severity === g.key);
          if (items.length === 0) return null;
          return (
            <div key={g.key}>
              <h4 className="mb-1.5 flex items-center gap-2 text-sm font-semibold">
                <StatusBadge status={g.key} /> {g.title} <span className="text-faint">({items.length})</span>
              </h4>
              <ul className="space-y-1.5">
                {items.map((f, i) => (
                  <li key={`${f.code}-${i}`} className="rounded-md border border-line p-2.5 text-[13px]">
                    <span>{f.message}</span>{" "}
                    <code className="ml-1 rounded bg-code px-1 font-mono text-[11px] text-muted">{f.code}</code>
                    {f.path ? <code className="ml-1 break-all font-mono text-[11px] text-faint">{f.path}</code> : null}
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </CardBody>
    </Card>
  );
}

function ComparePanel({ current, others }: { current: SpecDraft; others: SpecSummary[] }) {
  const [otherId, setOtherId] = useState("");
  const other = useSpec(otherId || undefined);
  const diff = useMemo(() => {
    if (!other.data) return null;
    const parsed = parseSpec(other.data.spec);
    return parsed.ok ? diffSpecs(parsed.spec, current) : null;
  }, [other.data, current]);

  if (others.length === 0) return null;
  const list = (title: string, items: string[]) =>
    items.length > 0 ? (
      <li>
        <span className="font-medium">{title}:</span> {items.map((x) => <code key={x} className="mr-1 rounded bg-code px-1 font-mono text-xs">{x}</code>)}
      </li>
    ) : null;
  return (
    <Card>
      <CardHeader as="h3" title="Compare revisions" description="What changed between another revision and the one shown above." />
      <CardBody className="space-y-3">
        <label htmlFor="cmp" className="block text-[13px] font-medium">
          Compare with
        </label>
        <Select id="cmp" value={otherId} onChange={(e) => setOtherId(e.target.value)} className="max-w-xs">
          <option value="">Select a revision…</option>
          {others.map((s) => (
            <option key={s.id} value={s.id}>
              v{s.version} ({s.status.replace("_", " ")})
            </option>
          ))}
        </Select>
        {other.isPending && otherId ? <SkeletonBlock rows={1} label="Loading revision" /> : null}
        {diff ? (
          diff.empty ? (
            <p className="text-sm text-muted">No structural differences.</p>
          ) : (
            <ul className="space-y-1.5 text-[13px]">
              {diff.agent.map((a) => (
                <li key={a.field}>
                  <span className="font-medium">Agent {a.field}:</span> <del className="text-danger-soft-ink">{a.from || "∅"}</del> → <ins className="text-ok-soft-ink no-underline">{a.to || "∅"}</ins>
                </li>
              ))}
              {list("Components added", diff.components.added)}
              {list("Components removed", diff.components.removed)}
              {list("Components changed", diff.components.changed)}
              {list("Actions added", diff.actions.added)}
              {list("Actions removed", diff.actions.removed)}
              {list("Actions changed", diff.actions.changed)}
              {diff.guardrails.added.length ? <li><span className="font-medium">Guardrails added:</span> {diff.guardrails.added.join(" · ")}</li> : null}
              {diff.guardrails.removed.length ? <li><span className="font-medium">Guardrails removed:</span> {diff.guardrails.removed.join(" · ")}</li> : null}
            </ul>
          )
        ) : null}
      </CardBody>
    </Card>
  );
}

function SpecDetail({ spec, project, all, onOpenPackage }: { spec: Spec; project: Project; all: SpecSummary[]; onOpenPackage: () => void }) {
  const { can } = useSession();
  const parsed = useMemo(() => parseSpec(spec.spec), [spec.spec]);
  const [draft, setDraft] = useState<SpecDraft | null>(parsed.ok ? parsed.spec : null);
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({});
  const [approveOpen, setApproveOpen] = useState(false);
  const [changesOpen, setChangesOpen] = useState(false);
  const [showErrors, setShowErrors] = useState(false);

  const editable = (spec.status === "draft" || spec.status === "in_review") && can("specs.edit");
  const dirty = parsed.ok && draft !== null && JSON.stringify(draft) !== JSON.stringify(parsed.spec);
  const clientErrors = useMemo(() => (draft && showErrors ? validateSpec(draft) : {}), [draft, showErrors]);
  const errors = { ...clientErrors, ...serverErrors };
  const keys = [["spec", spec.id], ["specs", project.id], ["project", project.id], ["dashboard"]] as const;

  const save = useApiMutation(
    (s: SpecDraft, idem) => run(api.PUT("/api/v1/specs/{spec_id}", { params: { path: { spec_id: spec.id } }, body: { expected_row_version: spec.row_version, spec: s }, headers: { "Idempotency-Key": idem } })),
    { toastError: false, success: "Spec saved", invalidate: keys.map((k) => [...k]) },
  );
  const submit = useApiMutation((_: void, idem) => run(api.POST("/api/v1/specs/{spec_id}/submit", { params: { path: { spec_id: spec.id } }, headers: { "Idempotency-Key": idem } })), { success: "Submitted for review", invalidate: keys.map((k) => [...k]) });
  const approve = useApiMutation((_: void, idem) => run(api.POST("/api/v1/specs/{spec_id}/approve", { params: { path: { spec_id: spec.id } }, headers: { "Idempotency-Key": idem } })), {
    toastError: false,
    success: "Spec approved — it is now immutable",
    invalidate: keys.map((k) => [...k]),
    onSuccess: () => setApproveOpen(false),
  });
  const requestChanges = useApiMutation(
    (comment: string, idem) => run(api.POST("/api/v1/specs/{spec_id}/request-changes", { params: { path: { spec_id: spec.id } }, body: { comment }, headers: { "Idempotency-Key": idem } })),
    { toastError: false, success: "Changes requested", invalidate: keys.map((k) => [...k]), onSuccess: () => setChangesOpen(false) },
  );
  const revise = useApiMutation((_: void, idem) => run(api.POST("/api/v1/specs/{spec_id}/revisions", { params: { path: { spec_id: spec.id } }, headers: { "Idempotency-Key": idem } })), {
    success: (s) => `Revision v${s.version} created`,
    invalidate: keys.map((k) => [...k]),
  });

  function doSave() {
    if (!draft) return;
    setShowErrors(true);
    setServerErrors({});
    save.mutate(draft, { onError: (e) => setServerErrors(fieldErrorMap(e)) });
  }

  const staleConflict = isApiError(save.error) && (save.error.code === "STALE_VERSION" || save.error.code === "VERSION_CONFLICT");
  const others = all.filter((s) => s.id !== spec.id);
  const clientErrorCount = draft ? Object.keys(validateSpec(draft)).length : 0;

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title={`Agent spec v${spec.version}`}
          description={`Created ${formatDateTime(spec.created_at)}${spec.approved_at ? ` · approved ${formatDateTime(spec.approved_at)}` : ""}`}
          actions={
            <>
              <StatusBadge status={spec.status} />
              {editable ? (
                <Button size="sm" icon={<Save aria-hidden className="h-3.5 w-3.5" />} disabled={!dirty} loading={save.isPending} onClick={doSave}>
                  Save changes
                </Button>
              ) : null}
              {spec.status === "draft" && can("specs.edit") ? (
                <Button size="sm" icon={<Send aria-hidden className="h-3.5 w-3.5" />} disabled={dirty} loading={submit.isPending} onClick={() => submit.mutate()}>
                  Submit for review
                </Button>
              ) : null}
              {spec.status === "in_review" && can("specs.approve") ? (
                <Button size="sm" icon={<MessageSquareWarning aria-hidden className="h-3.5 w-3.5" />} onClick={() => setChangesOpen(true)}>
                  Request changes
                </Button>
              ) : null}
              {(spec.status === "draft" || spec.status === "in_review") && can("specs.approve") ? (
                <Button size="sm" variant="primary" icon={<CheckCircle2 aria-hidden className="h-3.5 w-3.5" />} disabled={dirty || !spec.approvable} onClick={() => setApproveOpen(true)}>
                  Approve
                </Button>
              ) : null}
              {can("specs.edit") ? (
                <Button size="sm" icon={<Copy aria-hidden className="h-3.5 w-3.5" />} loading={revise.isPending} disabled={dirty} onClick={() => revise.mutate()}>
                  New revision
                </Button>
              ) : null}
            </>
          }
        />
        <CardBody className="space-y-3">
          {spec.status === "approved" ? (
            <Alert tone="success" title="Approved and read-only">
              <Lock aria-hidden className="mr-1 inline h-3.5 w-3.5" />
              This spec is immutable. Create a new revision to change it; approving that revision supersedes this one.{" "}
              <button type="button" className="font-medium underline underline-offset-2" onClick={onOpenPackage}>
                Go to package generation
              </button>
            </Alert>
          ) : null}
          {spec.status === "superseded" ? <Alert tone="info">This revision was superseded by a newer approved spec and is read-only.</Alert> : null}
          {!can("specs.edit") && (spec.status === "draft" || spec.status === "in_review") ? <Alert tone="info">Your role can read specs but not edit them.</Alert> : null}
          {spec.status === "in_review" && editable ? <Alert tone="info">Editing a spec in review withdraws it back to draft.</Alert> : null}
          {dirty && showErrors && clientErrorCount > 0 ? (
            <Alert tone="warning" live>
              {clientErrorCount} validation message{clientErrorCount === 1 ? "" : "s"} shown next to the fields below. The server re-validates on save.
            </Alert>
          ) : null}
          {staleConflict ? (
            <Alert tone="warning" title="Someone else changed this spec" live>
              Reload to get the latest version, then re-apply your edit.
            </Alert>
          ) : (
            <ApiErrorPanel error={save.error} title="The spec was not saved" showFieldErrors={Object.keys(serverErrors).length === 0} />
          )}
          <ApiErrorPanel error={submit.error} />
          <ApiErrorPanel error={revise.error} />
        </CardBody>
      </Card>

      <FindingsPanel spec={spec} />

      {parsed.ok && draft ? (
        <>
          <fieldset disabled={!editable} className={cn("min-w-0", !editable && "opacity-90")}>
            <legend className="sr-only">Agent spec {editable ? "editor" : "(read-only)"}</legend>
            <SpecEditor draft={draft} onChange={setDraft} errors={errors} />
          </fieldset>
          <ComparePanel current={draft} others={others} />
        </>
      ) : (
        <Alert tone="danger" title="This spec has an unrecognised shape">
          {parsed.ok ? null : parsed.error}
          <ScrollRegion as="pre" label="Raw spec JSON" className="mt-2 max-h-80 overflow-auto rounded bg-code p-2 font-mono text-xs text-ink">{JSON.stringify(spec.spec, null, 2)}</ScrollRegion>
        </Alert>
      )}

      <ConfirmDialog
        open={approveOpen}
        onOpenChange={(o) => {
          setApproveOpen(o);
          if (!o) approve.reset();
        }}
        title={`Approve spec v${spec.version}?`}
        description="Approval freezes this exact spec. Package generation, validation and deployment are bound to it; any later change needs a new revision and a new approval."
        confirmLabel="Approve spec"
        variant="primary"
        pending={approve.isPending}
        error={approve.error}
        onConfirm={() => approve.mutate()}
      />
      <ConfirmDialog
        open={changesOpen}
        onOpenChange={(o) => {
          setChangesOpen(o);
          if (!o) requestChanges.reset();
        }}
        title="Request changes"
        description="The spec returns to draft so the author can revise it. Your comment is recorded in the audit log."
        confirmLabel="Send back to draft"
        reasonLabel="What needs to change?"
        pending={requestChanges.isPending}
        error={requestChanges.error}
        onConfirm={(r) => requestChanges.mutate(r)}
      />
    </div>
  );
}

export function SpecTab({ project, specs, loading, onOpenPackage }: { project: Project; specs: SpecSummary[]; loading: boolean; onOpenPackage: () => void }) {
  const sorted = useMemo(() => [...specs].sort((a, b) => b.version - a.version), [specs]);
  const [selected, setSelected] = useState<string | null>(null);
  const defaultId = sorted.find((s) => s.status === "approved")?.id ?? sorted[0]?.id ?? null;
  const activeId = selected && sorted.some((s) => s.id === selected) ? selected : defaultId;
  const spec = useSpec(activeId ?? undefined);

  if (loading) return <SkeletonBlock rows={4} label="Loading specs" />;
  if (sorted.length === 0) {
    return (
      <Card>
        <EmptyState title="No agent spec yet" description="Analyze a requirement, then choose “Generate agent spec” on the Requirements tab. The spec is generated as a background job." />
      </Card>
    );
  }
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,16rem)_1fr]">
      <Card className="h-fit">
        <CardHeader title="Revisions" />
        <ul>
          {sorted.map((s) => (
            <li key={s.id} className="border-b border-line last:border-0">
              <button
                type="button"
                aria-current={s.id === activeId ? "true" : undefined}
                onClick={() => setSelected(s.id)}
                className={cn("block w-full px-4 py-3 text-left hover:bg-subtle/60", s.id === activeId && "bg-accent-soft/60")}
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium">v{s.version}</span>
                  <StatusBadge status={s.status} />
                </span>
                <span className="mt-1 flex gap-2 text-xs text-faint">
                  {s.error_count > 0 ? <span className="font-medium text-danger-fg">{s.error_count} errors</span> : <span>0 errors</span>}
                  <span>{s.warning_count} warnings</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </Card>
      <div className="min-w-0">
        {spec.isPending ? <SkeletonBlock rows={5} label="Loading spec" /> : null}
        {spec.isError ? <ApiErrorPanel error={spec.error} title="Could not load the spec" /> : null}
        {spec.data ? <SpecDetail key={`${spec.data.id}:${spec.data.row_version}`} spec={spec.data} project={project} all={sorted} onOpenPackage={onOpenPackage} /> : null}
      </div>
    </div>
  );
}

"use client";

import { ChevronDown, ChevronRight, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { z } from "zod";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { StatusBadge } from "@/components/StatusBadge";
import { jobErrorText } from "@/components/JobProgress";
import { Button } from "@/components/ui/button";
import { ScrollRegion } from "@/components/ui/scroll-region";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";
import { useSession } from "@/features/session/context";
import { api, run } from "@/lib/api/client";
import { useApiMutation, useInvalidate } from "@/lib/api/hooks";
import { isJobActive, useJob, useJobEvents } from "@/lib/api/queries";
import { formatDateTime, formatRelative, shortId } from "@/lib/format";
import { JOB_TYPE_LABELS, clearTrackedJobs, forgetJob, trackJob, useTrackedJobs, type TrackedJob } from "@/lib/jobs-store";
import { asRecord } from "@/lib/narrow";
import { cn } from "@/components/ui/cn";

function JobRow({ tracked }: { tracked: TrackedJob }) {
  const { orgId, can } = useSession();
  const [open, setOpen] = useState(false);
  const job = useJob(tracked.id);
  const active = isJobActive(job.data?.status);
  const events = useJobEvents(open ? tracked.id : null, active);
  const invalidate = useInvalidate();
  const cancel = useApiMutation(
    (_: void, idem) => run(api.POST("/api/v1/jobs/{job_id}/cancel", { params: { path: { job_id: tracked.id } }, headers: { "Idempotency-Key": idem } })),
    { success: "Job cancelled", onSuccess: () => invalidate("job", tracked.id) },
  );
  const panelId = `job-${tracked.id}`;
  const j = job.data;
  const result = j?.result ? asRecord(j.result) : null;

  return (
    <li className="border-b border-line last:border-0">
      <div className="flex items-center gap-2 px-4 py-3">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={panelId}
          onClick={() => setOpen((v) => !v)}
          className="flex min-w-0 flex-1 items-center gap-2 text-left"
        >
          {open ? <ChevronDown aria-hidden className="h-4 w-4 shrink-0 text-muted" /> : <ChevronRight aria-hidden className="h-4 w-4 shrink-0 text-muted" />}
          <span className="min-w-0">
            <span className="block truncate text-sm font-medium text-ink">{tracked.label}</span>
            <span className="block text-xs text-faint">
              {JOB_TYPE_LABELS[tracked.jobType] ?? tracked.jobType} · {formatRelative(tracked.startedAt)} · <code>{shortId(tracked.id)}</code>
            </span>
          </span>
        </button>
        {job.isPending ? <Skeleton className="h-5 w-16" /> : j ? <StatusBadge status={j.status} /> : <StatusBadge status="unknown" label="Unavailable" />}
      </div>
      {open ? (
        <div id={panelId} className="space-y-3 bg-subtle/40 px-4 pb-4 pt-1">
          {job.isError ? <ApiErrorPanel error={job.error} title="Could not load job" /> : null}
          {j ? (
            <dl className="grid grid-cols-2 gap-2 text-xs text-muted">
              <div>
                <dt className="font-medium uppercase tracking-wide text-faint">Created</dt>
                <dd>{formatDateTime(j.created_at)}</dd>
              </div>
              <div>
                <dt className="font-medium uppercase tracking-wide text-faint">Finished</dt>
                <dd>{formatDateTime(j.finished_at)}</dd>
              </div>
            </dl>
          ) : null}
          {j?.status === "failed" ? <p className="text-[13px] font-medium text-danger-fg">{jobErrorText(j)}</p> : null}
          {result && Object.keys(result).length > 0 ? (
            <ScrollRegion as="pre" label="Job result" className="max-h-40 overflow-auto rounded bg-code p-2 font-mono text-[11px] text-ink">{JSON.stringify(result, null, 2)}</ScrollRegion>
          ) : null}
          <div>
            <p className="mb-1 text-xs font-medium uppercase tracking-wide text-faint">Events</p>
            {events.isPending ? (
              <Skeleton className="h-8 w-full" />
            ) : (events.data ?? []).length === 0 ? (
              <p className="text-[13px] text-muted">No events yet.</p>
            ) : (
              <ol className="space-y-1 border-l-2 border-line pl-3">
                {(events.data ?? []).map((e) => (
                  <li key={e.id} className="text-[13px]">
                    <span className="mr-2 text-xs text-faint">{formatDateTime(e.created_at)}</span>
                    <span className={cn("text-ink", e.level === "error" && "text-danger-fg", e.level === "warning" && "text-warn-soft-ink")}>{e.message}</span>
                  </li>
                ))}
              </ol>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {tracked.href ? (
              <Link href={tracked.href} className="text-[13px] font-medium text-accent-fg underline-offset-2 hover:underline">
                Open related item
              </Link>
            ) : null}
            {active && can("generate.run") ? (
              <Button size="sm" variant="danger-outline" loading={cancel.isPending} onClick={() => cancel.mutate()}>
                Cancel job
              </Button>
            ) : null}
            {!active ? (
              <Button size="sm" variant="ghost" icon={<Trash2 aria-hidden className="h-3.5 w-3.5" />} onClick={() => forgetJob(orgId, tracked.id)}>
                Remove from list
              </Button>
            ) : null}
          </div>
        </div>
      ) : null}
    </li>
  );
}

const idSchema = z.uuid();

/** List of jobs started from this browser (the API has no job-list endpoint) + lookup of any job by id. */
export function JobsPanel({ withLookup = false }: { withLookup?: boolean }) {
  const { orgId } = useSession();
  const tracked = useTrackedJobs(orgId);
  const [lookup, setLookup] = useState("");
  const [lookupError, setLookupError] = useState<string | undefined>();

  function submitLookup(e: FormEvent) {
    e.preventDefault();
    const parsed = idSchema.safeParse(lookup.trim());
    if (!parsed.success) {
      setLookupError("Enter a valid job ID (UUID).");
      return;
    }
    setLookupError(undefined);
    trackJob(orgId, { id: parsed.data, job_type: "unknown" }, `Job ${shortId(parsed.data)}`);
    setLookup("");
  }

  return (
    <div className="space-y-4">
      {withLookup ? (
        <form onSubmit={submitLookup} className="flex flex-wrap items-start gap-2" aria-label="Look up a job">
          <div className="min-w-64 flex-1">
            <Input value={lookup} onChange={(e) => setLookup(e.target.value)} placeholder="Job ID (UUID)" aria-label="Job ID" aria-invalid={lookupError ? true : undefined} />
            {lookupError ? (
              <p role="alert" className="mt-1 text-xs font-medium text-danger-fg">
                {lookupError}
              </p>
            ) : null}
          </div>
          <Button type="submit">Track job</Button>
        </form>
      ) : null}
      {tracked.length === 0 ? (
        <EmptyState
          as={withLookup ? "h2" : "h3"}
          title="No jobs started from this browser"
          description="Discovery, analysis, generation, validation, test and deployment jobs you start appear here with live progress."
        />
      ) : (
        <>
          <ul className="overflow-hidden rounded-lg border border-line bg-surface" aria-label="Tracked jobs">
            {tracked.map((t) => (
              <JobRow key={t.id} tracked={t} />
            ))}
          </ul>
          <Button size="sm" variant="ghost" onClick={() => clearTrackedJobs(orgId)}>
            Clear list
          </Button>
        </>
      )}
    </div>
  );
}

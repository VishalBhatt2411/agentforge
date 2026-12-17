"use client";

import { useEffect, useRef } from "react";
import { StatusBadge } from "@/components/StatusBadge";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { useInvalidate } from "@/lib/api/hooks";
import { useJob, useJobEvents, isJobActive } from "@/lib/api/queries";
import type { Job } from "@/lib/api/types";
import { formatRelative } from "@/lib/format";
import { JOB_TYPE_LABELS } from "@/lib/jobs-store";
import { asRecord, asString } from "@/lib/narrow";
import { cn } from "@/components/ui/cn";

/** Query families whose contents a finished job can change (project status, spec/package lists, deployments). */
const PIPELINE_KEYS = ["project", "projects", "specs", "packages", "requirements", "deployments", "dashboard"] as const;

export function jobErrorText(job: Pick<Job, "error">): string | undefined {
  const e = asRecord(job.error);
  const msg = asString(e["message"]);
  const code = asString(e["code"]);
  if (!msg && !code) return job.error ? "The job failed." : undefined;
  return [code, msg].filter(Boolean).join(": ");
}

/**
 * Live progress of a background job: status, latest events, failure reason. Polls only while the job is active.
 * `onFinished` fires once when the job reaches a terminal state (use it to refresh the data the job produced).
 * Whatever a job produced can move the project through its pipeline, so the project record and its stage data are always
 * refreshed too — otherwise the header status and the "Next:" hint stay stale until a manual reload.
 */
export function JobProgress({
  jobId,
  label,
  onFinished,
  showEvents = true,
  className,
}: {
  jobId: string | null | undefined;
  label?: string;
  onFinished?: (job: Job) => void;
  showEvents?: boolean;
  className?: string;
}) {
  const job = useJob(jobId);
  const active = isJobActive(job.data?.status);
  const events = useJobEvents(showEvents ? jobId : null, active);
  const fired = useRef<string | null>(null);
  const invalidate = useInvalidate();

  const status = job.data?.status;
  const data = job.data;
  useEffect(() => {
    if (data && !isJobActive(data.status) && fired.current !== data.id) {
      fired.current = data.id;
      for (const key of PIPELINE_KEYS) void invalidate(key);
      onFinished?.(data);
    }
  }, [data, onFinished, invalidate]);

  if (!jobId) return null;
  if (job.isPending) return <Skeleton className="h-12 w-full" />;
  if (job.isError) return <ApiErrorPanel error={job.error} title="Could not load job status" />;
  const j = job.data;
  const err = jobErrorText(j);
  const latest = (events.data ?? []).slice(-4);

  return (
    <div className={cn("rounded-md border border-line bg-surface p-3", className)} data-testid="job-progress">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={j.status} />
        <span className="text-sm font-medium text-ink">{label ?? JOB_TYPE_LABELS[j.job_type] ?? j.job_type}</span>
        <span className="text-xs text-faint">started {formatRelative(j.created_at)}</span>
        {j.attempts > 1 ? <span className="text-xs text-faint">attempt {j.attempts}/{j.max_attempts}</span> : null}
      </div>
      <p aria-live="polite" className="sr-only">
        {label ?? j.job_type} {status}
      </p>
      {showEvents && latest.length > 0 ? (
        <ol className="mt-2 space-y-1 border-l-2 border-line pl-3">
          {latest.map((e) => (
            <li key={e.id} className="text-[13px] text-muted">
              <span className={cn(e.level === "error" && "text-danger-fg", e.level === "warning" && "text-warn-soft-ink")}>{e.message}</span>
            </li>
          ))}
        </ol>
      ) : null}
      {j.status === "failed" && err ? <p className="mt-2 text-[13px] font-medium text-danger-fg">{err}</p> : null}
    </div>
  );
}

"use client";

import * as RDialog from "@radix-ui/react-dialog";
import { ListChecks, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { JobsPanel } from "@/features/jobs/jobs-panel";
import { useDashboard } from "@/lib/api/queries";
import { cn } from "@/components/ui/cn";

/** Global "Jobs" button: shows the org's active background-job count (from /dashboard) and opens a live drawer. */
export function JobsIndicator() {
  const [open, setOpen] = useState(false);
  const dash = useDashboard(10_000);
  const active = dash.data?.jobs_active ?? 0;
  const failed = dash.data?.jobs_failed_24h ?? 0;

  return (
    <RDialog.Root open={open} onOpenChange={setOpen}>
      {/* Accessible name comes from the content (visible "Jobs" + count) so it always contains the visible label (WCAG 2.5.3). */}
      <RDialog.Trigger className="relative inline-flex h-9 shrink-0 items-center gap-2 rounded-md px-2 text-sm font-medium text-ink hover:bg-subtle sm:px-3">
        <ListChecks aria-hidden className="h-4 w-4" />
        <span className="max-sm:sr-only">Jobs</span>
        <span
          className={cn(
            "inline-flex min-w-5 items-center justify-center rounded-full px-1.5 text-xs font-semibold",
            active > 0 ? "af-pulse bg-accent text-accent-ink" : "bg-subtle text-muted",
          )}
        >
          {active}
          <span className="sr-only"> active</span>
        </span>
        {failed > 0 ? (
          <>
            <span aria-hidden className="h-2 w-2 rounded-full bg-danger" />
            <span className="sr-only">, {failed} failed in the last 24 hours</span>
          </>
        ) : null}
      </RDialog.Trigger>
      <RDialog.Portal>
        <RDialog.Overlay className="af-fade-in fixed inset-0 z-50 bg-black/40" />
        <RDialog.Content className="fixed bottom-0 right-0 top-0 z-50 flex w-full max-w-md flex-col border-l border-line bg-surface shadow-lg">
          <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
            <div>
              <RDialog.Title className="text-base font-semibold">Background jobs</RDialog.Title>
              <RDialog.Description className="mt-0.5 text-[13px] text-muted" aria-live="polite">
                {active} active{failed > 0 ? ` · ${failed} failed in the last 24h` : ""}
              </RDialog.Description>
            </div>
            <RDialog.Close aria-label="Close jobs drawer" className="rounded-md p-1.5 text-muted hover:bg-subtle hover:text-ink">
              <X aria-hidden className="h-4 w-4" />
            </RDialog.Close>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-4">
            <JobsPanel />
          </div>
          <div className="border-t border-line px-5 py-3 text-[13px]">
            <Link href="/jobs" onClick={() => setOpen(false)} className="-my-1 inline-block py-1 font-medium text-accent-fg hover:underline">
              Open jobs page
            </Link>
          </div>
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

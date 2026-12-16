"use client";

import { PageHeader } from "@/components/PageHeader";
import { Alert } from "@/components/ui/alert";
import { JobsPanel } from "./jobs-panel";

export function JobsView() {
  return (
    <>
      <PageHeader title="Background jobs" description="Discovery, AI generation, validation, tests and deployments all run as background jobs with live progress." />
      <Alert tone="info" className="mb-4">
        The API does not expose a job-list endpoint, so this page shows the jobs <strong>started from this browser</strong> and lets you track any other job by its ID. Active jobs refresh automatically; finished jobs stop polling.
      </Alert>
      <JobsPanel withLookup />
    </>
  );
}

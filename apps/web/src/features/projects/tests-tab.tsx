"use client";

import { FlaskConical, ListChecks, Play } from "lucide-react";
import { useMemo, useState } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { EnvironmentBadge } from "@/components/EnvironmentBadge";
import { JobProgress } from "@/components/JobProgress";
import { StatusBadge } from "@/components/StatusBadge";
import { Alert } from "@/components/ui/alert";
import { ScrollRegion } from "@/components/ui/scroll-region";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Field, Select } from "@/components/ui/form";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { useSession } from "@/features/session/context";
import { api, run } from "@/lib/api/client";
import { useApiMutation, useInvalidate, useTrackJob } from "@/lib/api/hooks";
import { isJobActive, useConnections, useTestCases, useTestRuns } from "@/lib/api/queries";
import type { Package, Project, TestCase, TestRun } from "@/lib/api/types";
import { formatDateTime, formatRelative, humanize } from "@/lib/format";
import { asBoolean, asNumber, asRecord, asRecordArray, asString, asStringArray } from "@/lib/narrow";

function anyActive(data: unknown): boolean {
  return Array.isArray(data) && data.some((r) => typeof r === "object" && r !== null && "status" in r && (r.status === "queued" || r.status === "running"));
}

function CaseCard({ c }: { c: TestCase }) {
  const d = asRecord(c.definition);
  const actions = asStringArray(d["expected_actions"]);
  return (
    <li className="rounded-md border border-line p-3 text-[13px]">
      <p className="font-medium text-ink">{c.test_name}</p>
      <p className="mt-1 text-muted">
        <span className="font-medium text-ink">Utterance:</span> {asString(d["utterance"]) ?? "—"}
      </p>
      {asString(d["expected_topic"]) ? (
        <p className="text-muted">
          <span className="font-medium text-ink">Expected topic:</span> <code className="font-mono text-xs">{asString(d["expected_topic"])}</code>
        </p>
      ) : null}
      {actions.length > 0 ? (
        <p className="text-muted">
          <span className="font-medium text-ink">Expected actions:</span> {actions.join(", ")}
        </p>
      ) : null}
      {asString(d["expected_outcome"]) ? (
        <p className="text-muted">
          <span className="font-medium text-ink">Expected outcome:</span> {asString(d["expected_outcome"])}
        </p>
      ) : null}
    </li>
  );
}

function RunResults({ run: t }: { run: TestRun }) {
  const r = asRecord(t.results);
  const err = asRecord(r["error"]);
  const failures = asRecordArray(r["failures"]);
  if (isJobActive(t.status)) return null;
  const total = asNumber(r["total"]);
  return (
    <div className="space-y-3">
      {Object.keys(err).length > 0 ? (
        <Alert tone="danger" title={asString(err["code"]) ?? "Test run error"} live>
          {asString(err["message"])}
        </Alert>
      ) : null}
      {total !== undefined ? (
        <p className="flex flex-wrap gap-2 text-[13px]">
          <Badge>{total} cases</Badge>
          <Badge tone="success">{asNumber(r["passed"]) ?? 0} passed</Badge>
          <Badge tone={(asNumber(r["failed"]) ?? 0) > 0 ? "danger" : "neutral"}>{asNumber(r["failed"]) ?? 0} failed</Badge>
        </p>
      ) : null}
      {asString(r["message"]) ? <Alert tone="warning">{asString(r["message"])}</Alert> : null}
      {asBoolean(r["spec_format_verified"]) === false ? (
        <p className="text-xs text-muted">The generated test-spec format has not been verified against Salesforce yet; treat results as provisional until verified in a real org.</p>
      ) : null}
      {failures.length > 0 ? (
        <div>
          <h4 className="mb-1 text-sm font-semibold">Failed cases</h4>
          <ul className="space-y-1.5">
            {failures.map((f, i) => (
              <li key={i} className="rounded-md border border-danger/30 bg-danger-soft/40 p-2 text-[13px]">
                <span className="font-medium">{asString(f["utterance"]) ?? `Test ${String(f["test"] ?? i + 1)}`}</span>
                {asStringArray(f["checks"]).length > 0 ? <span className="text-muted"> — failed checks: {asStringArray(f["checks"]).join(", ")}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {asString(r["tail"]) ? (
        <details>
          <summary className="cursor-pointer text-[13px] font-medium text-accent-fg">CLI output (tail)</summary>
          <ScrollRegion as="pre" label="CLI output" className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded-md bg-code p-3 font-mono text-xs">{asString(r["tail"])}</ScrollRegion>
        </details>
      ) : null}
    </div>
  );
}

export function TestsTab({ project, pkg }: { project: Project; pkg: Package | undefined }) {
  const { can } = useSession();
  const invalidate = useInvalidate();
  const track = useTrackJob();
  const specId = pkg?.spec_id;
  const cases = useTestCases(specId);
  const runs = useTestRuns(pkg?.id, (d) => (anyActive(d) ? 2500 : false));
  const conns = useConnections({ clientId: project.client_id });
  const eligible = (conns.data ?? []).filter((c) => c.status === "connected" && c.org_type !== "production");
  const [connectionId, setConnectionId] = useState("");
  const [genJob, setGenJob] = useState<string | null>(null);
  const effectiveConn = connectionId || eligible.find((c) => c.id === project.connection_id)?.id || eligible[0]?.id || "";
  const selected = eligible.find((c) => c.id === effectiveConn);

  const grouped = useMemo(() => {
    const m = new Map<string, TestCase[]>();
    for (const c of cases.data ?? []) m.set(c.test_type, [...(m.get(c.test_type) ?? []), c]);
    return [...m.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [cases.data]);

  const generate = useApiMutation(
    (_: void, idem) => run(api.POST("/api/v1/specs/{spec_id}/tests/generate", { params: { path: { spec_id: specId ?? "" } }, headers: { "Idempotency-Key": idem } })),
    {
      toastError: false,
      onSuccess: (job) => {
        setGenJob(job.id);
        track(job, "Generate test cases", `/projects/${project.id}?tab=tests`);
        void invalidate("dashboard");
      },
    },
  );
  const start = useApiMutation(
    (connection: string, idem) =>
      run(api.POST("/api/v1/packages/{package_id}/test-runs", { params: { path: { package_id: pkg?.id ?? "" } }, body: { connection_id: connection }, headers: { "Idempotency-Key": idem } })),
    {
      toastError: false,
      onSuccess: (r) => {
        if (r.job_id) track({ id: r.job_id, job_type: "testing.run_tests" }, "Agent test run", `/projects/${project.id}?tab=tests`);
        void invalidate("test-runs", pkg?.id);
        void invalidate("dashboard");
      },
    },
  );

  if (!pkg) {
    return (
      <Card>
        <EmptyState icon={<FlaskConical className="h-5 w-5" />} title="No package to test" description="Generate and validate a package first. Tests run against one exact package checksum." />
      </Card>
    );
  }
  const canRun = can("generate.run");
  const sortedRuns = [...(runs.data ?? [])].sort((a, b) => b.created_at.localeCompare(a.created_at));

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader
          title="Test cases"
          description="Generated from the approved spec: positive, negative, boundary, security, permission, hallucination, multi-turn and failure scenarios."
          actions={
            canRun ? (
              <Button variant="primary" size="sm" icon={<ListChecks aria-hidden className="h-3.5 w-3.5" />} loading={generate.isPending} onClick={() => generate.mutate()}>
                {(cases.data ?? []).length > 0 ? "Regenerate cases" : "Generate test cases"}
              </Button>
            ) : undefined
          }
        />
        <CardBody className="space-y-4">
          <ApiErrorPanel error={generate.error} title="Could not generate test cases" />
          {genJob ? <JobProgress jobId={genJob} label="Test generation" onFinished={() => void invalidate("test-cases", specId)} /> : null}
          {cases.isPending ? <SkeletonBlock rows={2} label="Loading test cases" /> : null}
          {cases.data && cases.data.length === 0 ? <p className="text-sm text-muted">No test cases yet.</p> : null}
          {grouped.map(([type, list]) => (
            <details key={type} className="rounded-md border border-line" open={grouped.length <= 2}>
              <summary className="flex cursor-pointer items-center gap-2 px-3 py-2 text-sm font-semibold">
                {humanize(type)} <Badge>{list.length}</Badge>
              </summary>
              <ul className="space-y-2 border-t border-line p-3">
                {list.map((c) => (
                  <CaseCard key={c.id} c={c} />
                ))}
              </ul>
            </details>
          ))}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Run agent tests" description="Executes the cases with the Salesforce CLI against a non-production org. Production orgs are excluded because tests can create and change data." />
        <CardBody className="space-y-4">
          {eligible.length === 0 && conns.data ? <Alert tone="warning">This client has no connected Sandbox or Developer Edition org. Connect one to run tests.</Alert> : null}
          <div className="grid gap-4 sm:grid-cols-[minmax(0,22rem)_1fr] sm:items-end">
            <Field label="Non-production org">
              {(p) => (
                <Select {...p} value={effectiveConn} onChange={(e) => setConnectionId(e.target.value)}>
                  {eligible.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label} ({c.org_type.replace("_", " ")})
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            {selected ? <EnvironmentBadge orgType={selected.org_type} /> : null}
          </div>
          {canRun ? (
            <Button variant="primary" icon={<Play aria-hidden className="h-4 w-4" />} disabled={!selected || (cases.data ?? []).length === 0} loading={start.isPending} onClick={() => selected && start.mutate(selected.id)}>
              Run tests
            </Button>
          ) : (
            <p className="text-[13px] text-muted">Your role can view test results but not start runs.</p>
          )}
          {(cases.data ?? []).length === 0 ? <p className="text-[13px] text-muted">Generate test cases first.</p> : null}
          <ApiErrorPanel error={start.error} title="Could not start the test run" />
        </CardBody>
      </Card>

      <section aria-label="Test runs" className="space-y-4">
        <h3 className="text-[15px] font-semibold">Runs for this package</h3>
        {runs.isPending ? <SkeletonBlock rows={2} label="Loading test runs" /> : null}
        {runs.data && sortedRuns.length === 0 ? <p className="text-sm text-muted">No test runs yet.</p> : null}
        {sortedRuns.map((t) => (
          <Card key={t.id}>
            <div className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3">
              <StatusBadge status={t.status} />
              <EnvironmentBadge orgType={t.org_type} size="sm" />
              <span className="text-xs text-faint">{formatRelative(t.created_at)}</span>
              {t.finished_at ? <span className="text-xs text-faint">finished {formatDateTime(t.finished_at)}</span> : null}
            </div>
            <CardBody className="space-y-3">
              {isJobActive(t.status) && t.job_id ? <JobProgress jobId={t.job_id} label="Agent test run" onFinished={() => void invalidate("test-runs", pkg.id)} /> : null}
              <RunResults run={t} />
            </CardBody>
          </Card>
        ))}
      </section>
    </div>
  );
}

"use client";

import { FlaskConical, ShieldCheck, Terminal } from "lucide-react";
import { useState } from "react";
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
import { isJobActive, useConnections, useValidations } from "@/lib/api/queries";
import type { Package, Project, ValidationRun } from "@/lib/api/types";
import { formatDateTime, formatRelative, humanize } from "@/lib/format";
import { asBoolean, asNumber, asRecord, asRecordArray, asString, previewValue } from "@/lib/narrow";

type Kind = "static" | "cli_agent_validate" | "cli_deploy_validate";

const KIND_LABEL: Record<string, string> = {
  static: "Static validation",
  cli_agent_validate: "CLI agent validate",
  cli_deploy_validate: "CLI deploy validate (check-only)",
};

function anyActive(data: unknown): boolean {
  return (
    Array.isArray(data) &&
    data.some((r) => typeof r === "object" && r !== null && "status" in r && (r.status === "queued" || r.status === "running"))
  );
}

export function ValidationResults({ run: v }: { run: ValidationRun }) {
  const r = asRecord(v.results);
  const checks = asRecordArray(r["checks"]);
  const err = asRecord(r["error"]);
  const summary = asRecord(r["summary"]);
  const tail = asString(r["tail"]);
  if (isJobActive(v.status)) return null;

  return (
    <div className="space-y-3">
      {Object.keys(err).length > 0 ? (
        <Alert tone="danger" title={asString(err["code"]) ?? "Validation error"} live>
          {asString(err["message"])}
        </Alert>
      ) : null}
      {checks.length > 0 ? (
        <>
          <p className="flex flex-wrap gap-2 text-[13px]">
            <Badge tone="success">{checks.filter((c) => c["status"] === "pass").length} passed</Badge>
            <Badge tone="warning">{asNumber(r["warnings"]) ?? checks.filter((c) => c["status"] === "warn").length} warnings</Badge>
            <Badge tone="danger">{asNumber(r["failed"]) ?? checks.filter((c) => c["status"] === "fail").length} failed</Badge>
          </p>
          <ScrollRegion label="Static validation checks" className="overflow-x-auto rounded-md border border-line">
            <table className="w-full text-left text-[13px]">
              <caption className="sr-only">Static validation checks</caption>
              <thead className="border-b border-line bg-subtle/60 text-xs uppercase tracking-wide text-muted">
                <tr>
                  <th scope="col" className="px-3 py-2">
                    Result
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Check
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Detail
                  </th>
                </tr>
              </thead>
              <tbody>
                {checks.map((c, i) => (
                  <tr key={i} className="border-b border-line align-top last:border-0">
                    <td className="px-3 py-2">
                      <StatusBadge status={asString(c["status"]) ?? "unknown"} />
                    </td>
                    <td className="px-3 py-2 font-mono text-xs">{asString(c["name"])}</td>
                    <td className="px-3 py-2">
                      {asString(c["detail"])}
                      {asString(c["path"]) ? <code className="ml-2 break-all font-mono text-[11px] text-faint">{asString(c["path"])}</code> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollRegion>
        </>
      ) : null}
      {asString(r["message"]) ? (
        <Alert tone={asBoolean(r["passed"]) ? "success" : "danger"} title={asBoolean(r["passed"]) ? "Salesforce CLI reported success" : "Salesforce CLI reported a problem"}>
          {asString(r["message"])}
        </Alert>
      ) : null}
      {Object.keys(summary).length > 0 ? (
        <dl className="grid gap-2 text-[13px] sm:grid-cols-3">
          {Object.entries(summary).map(([k, val]) => (
            <div key={k}>
              <dt className="text-xs font-medium uppercase tracking-wide text-faint">{humanize(k)}</dt>
              <dd>{previewValue(val, 80)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {asString(r["cli_version"]) || v.sf_org_id ? (
        <p className="text-xs text-muted">
          {asString(r["cli_version"]) ? <>CLI {asString(r["cli_version"])} · </> : null}
          {asString(r["org_type"]) ? <>Org type {asString(r["org_type"])} · </> : null}
          {v.sf_org_id ? (
            <>
              Org <code>{v.sf_org_id}</code>
            </>
          ) : null}
        </p>
      ) : null}
      {tail ? (
        <details>
          <summary className="cursor-pointer text-[13px] font-medium text-accent-fg">CLI output (tail)</summary>
          <ScrollRegion as="pre" label="CLI output" className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded-md bg-code p-3 font-mono text-xs">{tail}</ScrollRegion>
        </details>
      ) : null}
    </div>
  );
}

export function ValidationTab({ project, pkg }: { project: Project; pkg: Package | undefined }) {
  const { can } = useSession();
  const invalidate = useInvalidate();
  const track = useTrackJob();
  const runs = useValidations(pkg?.id, (d) => (anyActive(d) ? 2500 : false));
  const conns = useConnections({ clientId: project.client_id });
  const [connectionId, setConnectionId] = useState(project.connection_id);
  const connected = (conns.data ?? []).filter((c) => c.status === "connected");
  const selected = connected.find((c) => c.id === connectionId);

  const start = useApiMutation(
    (kind: Kind, idem) =>
      run(
        api.POST("/api/v1/packages/{package_id}/validations", {
          params: { path: { package_id: pkg?.id ?? "" } },
          body: kind === "static" ? { kind } : { kind, connection_id: connectionId },
          headers: { "Idempotency-Key": idem },
        }),
      ),
    {
      toastError: false,
      onSuccess: (r) => {
        if (r.job_id) {
          track({ id: r.job_id, job_type: r.kind === "static" ? "validation.static" : "validation.cli" }, KIND_LABEL[r.kind] ?? "Validation", `/projects/${project.id}?tab=validation`);
        }
        void invalidate("validations", pkg?.id);
        void invalidate("dashboard");
      },
    },
  );

  if (!pkg) {
    return (
      <Card>
        <EmptyState icon={<ShieldCheck className="h-5 w-5" />} title="Nothing to validate yet" description="Generate a package first. Validation always runs against one exact package checksum." />
      </Card>
    );
  }
  const sorted = [...(runs.data ?? [])].sort((a, b) => b.created_at.localeCompare(a.created_at));
  const canRun = can("generate.run");

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Run validation" description="Three layers: deterministic static checks, Salesforce CLI agent validation and a check-only deploy against the target org." />
        <CardBody className="space-y-4">
          {pkg.unverified_templates ? (
            <Alert tone="warning" title="Templates are unverified">
              Static validation will warn about this. The package can only be deployed after the CLI validations pass in a real org (ADR-0010).
            </Alert>
          ) : null}
          <div className="grid gap-4 sm:grid-cols-[minmax(0,22rem)_1fr] sm:items-end">
            <Field label="Salesforce org for CLI validation" hint="Static validation does not contact Salesforce.">
              {(p) => (
                <Select {...p} value={connectionId} onChange={(e) => setConnectionId(e.target.value)}>
                  {connected.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label} ({c.org_type.replace("_", " ")})
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            {selected ? <EnvironmentBadge orgType={selected.org_type} /> : null}
          </div>
          {selected?.org_type === "production" ? (
            <Alert tone="danger" title="Production org selected">
              A check-only deploy does not change the org, but production deployment later requires a successful check-only validation of this exact package within the freshness window.
            </Alert>
          ) : null}
          {canRun ? (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" icon={<ShieldCheck aria-hidden className="h-4 w-4" />} loading={start.isPending && start.variables === "static"} onClick={() => start.mutate("static")}>
                Static validation
              </Button>
              <Button icon={<Terminal aria-hidden className="h-4 w-4" />} disabled={!selected} loading={start.isPending && start.variables === "cli_agent_validate"} onClick={() => start.mutate("cli_agent_validate")}>
                CLI agent validate
              </Button>
              <Button icon={<FlaskConical aria-hidden className="h-4 w-4" />} disabled={!selected} loading={start.isPending && start.variables === "cli_deploy_validate"} onClick={() => start.mutate("cli_deploy_validate")}>
                CLI deploy validate (check-only)
              </Button>
            </div>
          ) : (
            <p className="text-[13px] text-muted">Your role can view validation results but not start validations.</p>
          )}
          <ApiErrorPanel error={start.error} title="Could not start validation" />
        </CardBody>
      </Card>

      <section aria-label="Validation runs" className="space-y-4">
        <h3 className="text-[15px] font-semibold">Runs for this package</h3>
        {runs.isPending ? <SkeletonBlock rows={2} label="Loading validation runs" /> : null}
        {runs.isError ? <ApiErrorPanel error={runs.error} /> : null}
        {runs.data && sorted.length === 0 ? <p className="text-sm text-muted">No validations have been run for this package.</p> : null}
        {sorted.map((v) => (
          <Card key={v.id}>
            <div className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3">
              <StatusBadge status={v.status} />
              <span className="text-sm font-semibold">{KIND_LABEL[v.kind] ?? humanize(v.kind)}</span>
              <span className="text-xs text-faint">
                {formatRelative(v.created_at)} · {v.validator_version}
              </span>
              {v.finished_at ? <span className="text-xs text-faint">finished {formatDateTime(v.finished_at)}</span> : null}
            </div>
            <CardBody className="space-y-3">
              {isJobActive(v.status) && v.job_id ? (
                <JobProgress jobId={v.job_id} label={KIND_LABEL[v.kind] ?? "Validation"} onFinished={() => void invalidate("validations", pkg.id)} />
              ) : null}
              <ValidationResults run={v} />
            </CardBody>
          </Card>
        ))}
      </section>
    </div>
  );
}

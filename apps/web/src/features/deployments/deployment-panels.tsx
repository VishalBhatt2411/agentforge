"use client";

import { CircleAlert, CircleCheck, CircleDashed, CircleX } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChecksumView } from "@/components/ChecksumView";
import { EnvironmentBadge } from "@/components/EnvironmentBadge";
import { StatusBadge } from "@/components/StatusBadge";
import { Alert } from "@/components/ui/alert";
import { ScrollRegion } from "@/components/ui/scroll-region";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { cn } from "@/components/ui/cn";
import { CopyButton } from "@/components/ui/copy-button";
import { Table, TD, TH, THead, TR } from "@/components/ui/table";
import { useSession } from "@/features/session/context";
import { api, run } from "@/lib/api/client";
import { orgKey } from "@/lib/api/hooks";
import type { Attempt, Blocker, Connection, DeploymentDetail, Policy } from "@/lib/api/types";
import { formatDateTime, formatRelative, humanize } from "@/lib/format";
import { asBoolean, asRecord, asRecordArray, asString, previewValue } from "@/lib/narrow";

// ───────────────────────────── timeline ─────────────────────────────
type StepState = "done" | "current" | "todo" | "failed" | "skipped";

interface Step {
  id: string;
  label: string;
  state: StepState;
  at?: string | null | undefined;
}

export function buildTimeline(d: Pick<DeploymentDetail, "status" | "created_at" | "submitted_at" | "decided_at" | "completed_at" | "attempts">): Step[] {
  const s = d.status;
  const rejected = s === "rejected";
  const startedAt = (d.attempts ?? []).map((a) => a.started_at).sort()[0];
  const failedBeforeDeploy = s === "failed" && (d.attempts ?? []).every((a) => a.status === "blocked") ;
  const steps: Step[] = [
    { id: "draft", label: "Draft", state: s === "draft" ? "current" : "done", at: d.created_at },
    { id: "pending", label: "Pending approval", state: s === "draft" ? "todo" : s === "pending_approval" ? "current" : "done", at: d.submitted_at },
  ];
  if (rejected) {
    steps.push({ id: "rejected", label: "Rejected", state: "failed", at: d.decided_at });
    return steps;
  }
  const approvedReached = ["approved", "deploying", "succeeded", "failed"].includes(s) && d.decided_at !== null;
  steps.push({ id: "approved", label: "Approved", state: s === "approved" ? "current" : approvedReached ? "done" : "todo", at: d.decided_at });
  const deployed = s === "deploying" || s === "succeeded" || (s === "failed" && !failedBeforeDeploy && Boolean(startedAt));
  steps.push({ id: "deploying", label: "Deploying", state: s === "deploying" ? "current" : deployed ? "done" : failedBeforeDeploy ? "skipped" : "todo", at: startedAt });
  steps.push({
    id: "result",
    label: s === "failed" ? "Failed" : "Succeeded",
    state: s === "succeeded" ? "done" : s === "failed" ? "failed" : "todo",
    at: d.completed_at,
  });
  return steps;
}

export function DeploymentTimeline({ deployment }: { deployment: DeploymentDetail }) {
  const steps = buildTimeline(deployment);
  return (
    <ol aria-label="Deployment status timeline" className="grid grid-cols-2 gap-2 sm:grid-flow-col sm:auto-cols-fr sm:grid-cols-none">
      {steps.map((st) => (
        <li
          key={st.id}
          aria-current={st.state === "current" ? "step" : undefined}
          className={cn(
            "min-w-0 rounded-md border p-2.5 sm:p-3",
            st.state === "done" && "border-transparent bg-ok-soft text-ok-soft-ink",
            st.state === "current" && "border-accent bg-accent-soft text-accent-soft-ink",
            st.state === "failed" && "border-transparent bg-danger-soft text-danger-soft-ink",
            (st.state === "todo" || st.state === "skipped") && "border-line bg-surface text-faint",
          )}
        >
          <div className="flex items-center gap-2 text-sm font-semibold">
            {st.state === "done" ? <CircleCheck aria-hidden className="h-4 w-4" /> : st.state === "failed" ? <CircleX aria-hidden className="h-4 w-4" /> : <CircleDashed aria-hidden className="h-4 w-4" />}
            {st.label}
            <span className="sr-only">
              {st.state === "done" ? " — completed" : st.state === "current" ? " — current step" : st.state === "failed" ? " — failed or rejected" : st.state === "skipped" ? " — not reached" : " — not yet"}
            </span>
          </div>
          <p className="mt-0.5 text-xs">{st.at ? formatDateTime(st.at) : st.state === "skipped" ? "Not reached" : "—"}</p>
        </li>
      ))}
    </ol>
  );
}

// ───────────────────────────── binding card ─────────────────────────────
function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs font-medium uppercase tracking-wide text-faint">{label}</dt>
      <dd className="mt-0.5 break-words text-sm text-ink [&_a]:-my-1 [&_a]:inline-block [&_a]:break-all [&_a]:py-1">{children}</dd>
    </div>
  );
}

export function BindingCard({
  d,
  connection,
  connectionLabel,
  nameOf,
  clientId,
}: {
  d: DeploymentDetail;
  connection: Connection | undefined;
  connectionLabel: string;
  nameOf: (id: string | null | undefined) => string;
  clientId: string | undefined;
}) {
  const a = d.approval;
  return (
    <Card>
      <CardHeader title="What this deployment is bound to" description="An approval is valid for exactly one deployment, one target org and one package checksum. Any change voids it." />
      <CardBody className="space-y-5">
        <div>
          <p className="mb-1.5 text-xs font-medium uppercase tracking-wide text-faint">Package checksum (SHA-256, full)</p>
          <ChecksumView checksum={d.package_checksum} variant="block" />
          <p className="mt-1 text-xs text-muted">
            Short form: <code className="font-mono">{d.package_checksum.slice(0, 12)}</code>
          </p>
        </div>
        <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2 lg:grid-cols-3">
          <Row label="Deployment ID">
            <code className="font-mono text-xs">{d.id}</code> <CopyButton value={d.id} label="Copy deployment ID" />
          </Row>
          <Row label="Package ID">
            <Link href={`/projects/${d.project_id}?tab=package`} className="font-mono text-xs text-accent-fg hover:underline">
              {d.package_id}
            </Link>
          </Row>
          <Row label="Project">
            <Link href={`/projects/${d.project_id}`} className="text-accent-fg hover:underline">
              Open project
            </Link>
          </Row>
          <Row label="Target org ID">
            <code className="font-mono text-xs">{d.sf_org_id}</code> <CopyButton value={d.sf_org_id} label="Copy target org ID" />
          </Row>
          <Row label="Environment">
            <EnvironmentBadge orgType={d.org_type} />
          </Row>
          <Row label="Connection">
            {clientId ? (
              <Link href={`/clients/${clientId}`} className="text-accent-fg hover:underline">
                {connectionLabel}
              </Link>
            ) : (
              connectionLabel
            )}
            {connection ? (
              <span className="ml-2">
                <StatusBadge status={connection.status} />
              </span>
            ) : null}
          </Row>
          <Row label="Validation run">{d.validation_run_id ? <code className="font-mono text-xs">{d.validation_run_id}</code> : <span className="text-muted">none</span>}</Row>
          <Row label="Test run">{d.test_run_id ? <code className="font-mono text-xs">{d.test_run_id}</code> : <span className="text-muted">none</span>}</Row>
          <Row label="Requested by">{nameOf(d.requested_by)}</Row>
          <Row label="Approver">{a ? `${nameOf(a.approver_id)} (${a.approver_role})` : <span className="text-muted">not decided yet</span>}</Row>
          <Row label="Created">{formatDateTime(d.created_at)}</Row>
          <Row label="Submitted">{formatDateTime(d.submitted_at)}</Row>
          <Row label="Decided">{formatDateTime(d.decided_at)}</Row>
          <Row label="Completed">{formatDateTime(d.completed_at)}</Row>
        </dl>
        {d.notes ? (
          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-faint">Requester notes</p>
            <p className="mt-0.5 whitespace-pre-wrap text-sm">{d.notes}</p>
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}

// ───────────────────────────── approval record ─────────────────────────────
export function ApprovalCard({ d, nameOf }: { d: DeploymentDetail; nameOf: (id: string | null | undefined) => string }) {
  const a = d.approval;
  if (!a) return null;
  const matches = a.package_checksum === d.package_checksum && a.sf_org_id === d.sf_org_id && a.deployment_id === d.id && a.connection_id === d.connection_id;
  return (
    <Card>
      <CardHeader
        title="Approval record"
        actions={
          <>
            <StatusBadge status={a.revoked ? "revoked" : a.decision} />
            {a.revoked ? null : matches ? <Badge tone="success">Bound facts match</Badge> : <Badge tone="danger">Bound facts differ</Badge>}
          </>
        }
      />
      <CardBody className="space-y-4">
        {!matches && !a.revoked ? (
          <Alert tone="danger" title="This approval no longer matches the deployment" live>
            The approved checksum, org or connection differs from the deployment. The worker will refuse to execute it.
          </Alert>
        ) : null}
        <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
          <Row label="Decision">
            {humanize(a.decision)} by {nameOf(a.approver_id)} ({a.approver_role}) · {formatDateTime(a.created_at)}
          </Row>
          <Row label="Approved checksum">
            <ChecksumView checksum={a.package_checksum} />
          </Row>
          <Row label="Approved org">
            <code className="font-mono text-xs">{a.sf_org_id}</code>
          </Row>
          <Row label="Approved validation run">{a.validation_run_id ? <code className="font-mono text-xs">{a.validation_run_id}</code> : "none"}</Row>
          {a.comments ? <Row label="Comments">{a.comments}</Row> : null}
          {a.revoked ? (
            <Row label="Revoked">
              {formatDateTime(a.revoked_at)} by {nameOf(a.revoked_by)} — {a.revoke_reason ?? "no reason recorded"}
            </Row>
          ) : null}
        </dl>
      </CardBody>
    </Card>
  );
}

// ───────────────────────────── blockers ─────────────────────────────
const BLOCKER_HINTS: Record<string, { text: string; href?: string; label?: string }> = {
  PRODUCTION_DISABLED_BY_POLICY: { text: "An Owner must enable production deployments in the tenant policy.", href: "/settings?tab=policy", label: "Open tenant policy" },
  PRODUCTION_CONNECTION_NOT_ENABLED: { text: "An Owner must mark this production connection deploy-enabled.", href: "/clients", label: "Open clients" },
  PACKAGE_NOT_VALIDATED: { text: "Run a passing validation of this exact package." },
  PRODUCTION_VALIDATION_NO_JOB: { text: "Run a check-only “CLI deploy validate” against the production org so it can be quick-deployed." },
  PRODUCTION_TESTS_WRONG_ENV: { text: "Agent tests must have passed in a non-production org for this same package checksum." },
  PACKAGE_SUPERSEDED: { text: "A newer package exists. Create a new deployment for it." },
  CONNECTION_NOT_CONNECTED: { text: "The Salesforce connection is not usable. Reconnect it from the client page." },
  SELF_APPROVAL_FORBIDDEN: { text: "A different Owner or Admin must approve this deployment." },
};

export function BlockersCard({ blockers, projectId }: { blockers: Blocker[]; projectId: string }) {
  return (
    <Card>
      <CardHeader
        title="Blockers"
        description="Why execution would be refused right now, according to the database. The worker re-checks everything live before it runs."
        actions={blockers.length === 0 ? <Badge tone="success">None</Badge> : <Badge tone="danger">{blockers.length} open</Badge>}
      />
      <CardBody>
        {blockers.length === 0 ? (
          <p className="flex items-center gap-2 text-sm text-ok-soft-ink">
            <CircleCheck aria-hidden className="h-4 w-4" /> No blockers reported.
          </p>
        ) : (
          <ul aria-label="Open blockers" className="space-y-2">
            {blockers.map((b) => {
              const hint = BLOCKER_HINTS[b.code];
              return (
                <li key={`${b.code}:${b.message}`} className="flex gap-3 rounded-md border border-danger/30 bg-danger-soft/40 p-3">
                  <CircleX aria-hidden className="mt-0.5 h-4 w-4 shrink-0 text-danger-fg" />
                  <div className="min-w-0 text-[13px]">
                    <p className="font-medium text-ink">{b.message}</p>
                    <p className="mt-0.5">
                      <code className="rounded bg-code px-1 font-mono text-[11px] text-muted">{b.code}</code>
                    </p>
                    {hint ? (
                      <p className="mt-1 text-muted">
                        {hint.text}{" "}
                        {hint.href ? (
                          <Link href={hint.href} className="font-medium text-accent-fg hover:underline">
                            {hint.label}
                          </Link>
                        ) : null}
                        {b.code === "PACKAGE_NOT_VALIDATED" || b.code === "PRODUCTION_TESTS_WRONG_ENV" || b.code === "PRODUCTION_VALIDATION_NO_JOB" ? (
                          <Link href={`/projects/${projectId}?tab=${b.code === "PRODUCTION_TESTS_WRONG_ENV" ? "tests" : "validation"}`} className="font-medium text-accent-fg hover:underline">
                            Go to {b.code === "PRODUCTION_TESTS_WRONG_ENV" ? "tests" : "validation"}
                          </Link>
                        ) : null}
                      </p>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </CardBody>
    </Card>
  );
}

// ───────────────────────────── production safeguards ─────────────────────────────
type CheckState = "pass" | "fail" | "unknown";

function CheckItem({ state, title, detail }: { state: CheckState; title: string; detail: ReactNode }) {
  const Icon = state === "pass" ? CircleCheck : state === "fail" ? CircleX : CircleAlert;
  return (
    <li className="flex gap-3 rounded-md border border-line p-3">
      <Icon aria-hidden className={cn("mt-0.5 h-4 w-4 shrink-0", state === "pass" && "text-ok-soft-ink", state === "fail" && "text-danger-fg", state === "unknown" && "text-warn-soft-ink")} />
      <div className="text-[13px]">
        <p className="font-medium text-ink">
          {title} <span className="sr-only">{state === "pass" ? "— satisfied" : state === "fail" ? "— not satisfied" : "— unknown"}</span>
        </p>
        <p className="text-muted">{detail}</p>
      </div>
    </li>
  );
}

/**
 * Informational mirror of the production safeguards (ADR-0002). The API's `blockers` and the worker's pre-flight are
 * authoritative; this just makes each condition visible.
 */
export function ProductionSafeguards({ d, connection, policy }: { d: DeploymentDetail; connection: Connection | undefined; policy: Policy | null | undefined }) {
  const { orgId } = useSession();
  const validation = useQuery({
    queryKey: orgKey(orgId, "validation", d.validation_run_id),
    enabled: Boolean(d.validation_run_id),
    queryFn: () => run(api.GET("/api/v1/validations/{run_id}", { params: { path: { run_id: d.validation_run_id ?? "" } } })),
  });
  const tests = useQuery({
    queryKey: orgKey(orgId, "test-run", d.test_run_id),
    enabled: Boolean(d.test_run_id),
    queryFn: () => run(api.GET("/api/v1/test-runs/{run_id}", { params: { path: { run_id: d.test_run_id ?? "" } } })),
  });
  const hours = policy?.validation_freshness_hours;
  const v = validation.data;
  const t = tests.data;
  const finished = v?.finished_at ? new Date(v.finished_at).getTime() : null;
  const fresh = finished !== null && hours !== undefined ? Date.now() - finished <= hours * 3_600_000 : null;

  return (
    <Card className="border-danger/40">
      <CardHeader title="Production safeguards" description="Every condition below must hold. The worker re-verifies them immediately before executing." />
      <CardBody>
        <ul aria-label="Production safeguards" className="space-y-2">
          <CheckItem
            state={policy ? (policy.production_deployments_enabled ? "pass" : "fail") : "unknown"}
            title="Tenant policy allows production deployments"
            detail={policy ? (policy.production_deployments_enabled ? "Enabled by an Owner." : "Disabled. An Owner must enable it in tenant policy.") : "Policy not loaded."}
          />
          <CheckItem
            state={connection ? (connection.deploy_enabled ? "pass" : "fail") : "unknown"}
            title="Connection is flagged deploy-enabled"
            detail={connection ? (connection.deploy_enabled ? `${connection.label} is enabled for deployments.` : `${connection.label} is not deploy-enabled.`) : "Connection not loaded."}
          />
          <CheckItem
            state={!d.validation_run_id ? "fail" : !v ? "unknown" : v.status === "passed" && v.kind === "cli_deploy_validate" && v.package_checksum === d.package_checksum ? (fresh === false ? "fail" : "pass") : "fail"}
            title="Fresh check-only validation of this exact package"
            detail={
              !d.validation_run_id
                ? "No validation run is attached."
                : !v
                  ? "Loading validation run…"
                  : `${humanize(v.kind)} ${v.status} ${formatRelative(v.finished_at ?? v.created_at)}${hours !== undefined ? ` (window: ${hours}h)` : ""}${v.package_checksum !== d.package_checksum ? " — checksum differs from this deployment" : ""}.`
            }
          />
          <CheckItem
            state={!d.test_run_id ? "fail" : !t ? "unknown" : t.status === "passed" && t.org_type !== "production" && t.package_checksum === d.package_checksum ? "pass" : "fail"}
            title="Agent tests passed in a non-production org for this checksum"
            detail={!d.test_run_id ? "No test run is attached." : !t ? "Loading test run…" : `Tests ${t.status} in a ${humanize(t.org_type)} org ${formatRelative(t.finished_at ?? t.created_at)}.`}
          />
          <CheckItem state="pass" title="Self-approval is always denied for production" detail="A different Owner or Admin must approve. The requester cannot." />
          <CheckItem state="pass" title="No automatic agent activation" detail="Deployment never activates the agent; activation is a separate capability." />
        </ul>
      </CardBody>
    </Card>
  );
}

// ───────────────────────────── attempts ─────────────────────────────
function AttemptCard({ a }: { a: Attempt }) {
  const pre = asRecord(a.preflight);
  const violations = asRecordArray(pre["violations"]);
  const invalidated = asBoolean(pre["approval_invalidated"]) === true;
  const result = asRecord(a.result);
  const error = asRecord(a.error);
  const comps = a.components ?? [];
  return (
    <li className="rounded-lg border border-line">
      <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-3">
        <StatusBadge status={a.status} />
        <span className="text-sm font-medium">Attempt started {formatDateTime(a.started_at)}</span>
        {a.mode ? <Badge>{a.mode} deploy</Badge> : null}
        {a.cli_version ? <span className="text-xs text-faint">CLI {a.cli_version}</span> : null}
        {a.finished_at ? <span className="text-xs text-faint">finished {formatDateTime(a.finished_at)}</span> : null}
      </div>
      <div className="space-y-3 p-4">
        {a.status === "blocked" || violations.length > 0 ? (
          <div className="space-y-2">
            <p className="text-sm font-semibold">Pre-flight result: {asBoolean(pre["passed"]) ? "passed" : "blocked — nothing was executed"}</p>
            {violations.length > 0 ? (
              <ul aria-label="Pre-flight violations" className="space-y-1.5">
                {violations.map((v, i) => (
                  <li key={i} className="flex gap-2 rounded-md border border-danger/30 bg-danger-soft/40 p-2 text-[13px]">
                    <CircleX aria-hidden className="mt-0.5 h-4 w-4 shrink-0 text-danger-fg" />
                    <span>
                      {asString(v["message"])} <code className="ml-1 rounded bg-code px-1 font-mono text-[11px] text-muted">{asString(v["code"])}</code>
                    </span>
                  </li>
                ))}
              </ul>
            ) : null}
            {invalidated ? (
              <Alert tone="danger" title="The approval was invalidated" live>
                What would have run no longer matches what was approved. This approval is void; create a new deployment and obtain a new approval.
              </Alert>
            ) : a.status === "blocked" ? (
              <Alert tone="warning">The approval is intact. Fix the violations above, then execute again.</Alert>
            ) : null}
          </div>
        ) : null}
        {Object.keys(result).length > 0 ? (
          <div className="text-[13px]">
            {asString(result["message"]) ? <p>{asString(result["message"])}</p> : null}
            {Object.keys(asRecord(result["summary"])).length > 0 ? (
              <dl className="mt-2 grid gap-2 sm:grid-cols-3">
                {Object.entries(asRecord(result["summary"])).map(([k, val]) => (
                  <div key={k}>
                    <dt className="text-xs font-medium uppercase tracking-wide text-faint">{humanize(k)}</dt>
                    <dd>{previewValue(val, 60)}</dd>
                  </div>
                ))}
              </dl>
            ) : null}
            {asString(result["tail"]) ? (
              <details className="mt-2">
                <summary className="cursor-pointer font-medium text-accent-fg">CLI output (tail)</summary>
                <ScrollRegion as="pre" label="CLI output" className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap rounded-md bg-code p-3 font-mono text-xs">{asString(result["tail"])}</ScrollRegion>
              </details>
            ) : null}
          </div>
        ) : null}
        {Object.keys(error).length > 0 ? (
          <Alert tone="danger" title={asString(error["code"]) ?? "Execution error"}>
            {asString(error["message"]) ?? previewValue(error, 300)}
          </Alert>
        ) : null}
        {a.sf_deploy_job_id ? (
          <p className="text-xs text-muted">
            Salesforce deploy job <code className="font-mono">{a.sf_deploy_job_id}</code>
          </p>
        ) : null}
        {comps.length > 0 ? (
          <Table aria-label="Deployed components">
            <THead>
              <tr>
                <TH>Type</TH>
                <TH>Name</TH>
                <TH>Status</TH>
                <TH>Problem</TH>
              </tr>
            </THead>
            <tbody>
              {comps.map((c, i) => (
                <TR key={`${c.component_type}:${c.full_name}:${i}`}>
                  <TD className="text-xs">{c.component_type}</TD>
                  <TD className="font-mono text-xs">{c.full_name}</TD>
                  <TD>
                    <StatusBadge status={c.status} />
                  </TD>
                  <TD className="text-[13px] text-danger-fg">{c.problem ?? ""}</TD>
                </TR>
              ))}
            </tbody>
          </Table>
        ) : null}
      </div>
    </li>
  );
}

export function AttemptsCard({ attempts }: { attempts: Attempt[] }) {
  const sorted = [...attempts].sort((a, b) => b.started_at.localeCompare(a.started_at));
  return (
    <Card>
      <CardHeader title="Execution attempts" description="Each attempt records its pre-flight result, outcome and the components Salesforce reported." />
      <CardBody>
        {sorted.length === 0 ? <p className="text-sm text-muted">No execution has been attempted yet.</p> : <ul className="space-y-4">{sorted.map((a) => <AttemptCard key={a.id} a={a} />)}</ul>}
      </CardBody>
    </Card>
  );
}

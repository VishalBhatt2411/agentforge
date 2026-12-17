"use client";

import { Ban, CheckCircle2, Play, RefreshCw, Send, XCircle } from "lucide-react";
import { useState } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { EnvironmentBadge } from "@/components/EnvironmentBadge";
import { JobProgress } from "@/components/JobProgress";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { PageSkeleton } from "@/components/ui/skeleton";
import { useConnectionLookup, useMemberLookup } from "@/features/common/lookups";
import { useSession } from "@/features/session/context";
import { api, run } from "@/lib/api/client";
import { useDocumentTitle } from "@/lib/use-document-title";
import { isApiError } from "@/lib/api/errors";
import { useApiMutation, useInvalidate, useTrackJob } from "@/lib/api/hooks";
import { useConnection, useDeployment, useOrganization } from "@/lib/api/queries";
import { canRunDeployments } from "@/lib/permissions";
import { shortId } from "@/lib/format";
import { ApprovalCard, AttemptsCard, BindingCard, BlockersCard, DeploymentTimeline, ProductionSafeguards } from "./deployment-panels";
import { DecisionDialog, type BindingFacts, type DecisionKind } from "./decision-dialog";

export function DeploymentDetailView({ deploymentId }: { deploymentId: string }) {
  const { me, can, role } = useSession();
  const invalidate = useInvalidate();
  const track = useTrackJob();
  const [polling, setPolling] = useState(false);
  const [dialog, setDialog] = useState<DecisionKind | null>(null);
  const [reconcileOpen, setReconcileOpen] = useState(false);
  const q = useDeployment(deploymentId, (d) => {
    const s = typeof d === "object" && d !== null && "status" in d ? (d as { status?: unknown }).status : undefined;
    return s === "deploying" || (polling && s !== "failed" && s !== "succeeded" && s !== "rejected") ? 3000 : false;
  });
  const dep = q.data;
  useDocumentTitle(dep ? `Deployment ${dep.id.slice(0, 8)}` : undefined);
  const connection = useConnection(dep?.connection_id);
  const conns = useConnectionLookup();
  const org = useOrganization();
  const nameOf = useMemberLookup();

  const refresh = async (): Promise<void> => {
    await Promise.all([invalidate("deployment", deploymentId), invalidate("deployments"), invalidate("dashboard")]);
  };
  const decide = useApiMutation(
    (v: { kind: "approve" | "reject" | "revoke"; text: string }, idem) => {
      const params = { path: { deployment_id: deploymentId } };
      const headers = { "Idempotency-Key": idem };
      if (v.kind === "approve") return run(api.POST("/api/v1/deployments/{deployment_id}/approve", { params, body: { comments: v.text || null }, headers }));
      if (v.kind === "reject") return run(api.POST("/api/v1/deployments/{deployment_id}/reject", { params, body: { comments: v.text }, headers }));
      return run(api.POST("/api/v1/deployments/{deployment_id}/revoke", { params, body: { reason: v.text }, headers }));
    },
    {
      toastError: false,
      success: (_, v) => (v.kind === "approve" ? "Deployment approved" : v.kind === "reject" ? "Deployment rejected" : "Approval revoked"),
      onSuccess: async () => {
        setDialog(null);
        await refresh();
      },
    },
  );
  const submit = useApiMutation((_: void, idem) => run(api.POST("/api/v1/deployments/{deployment_id}/submit", { params: { path: { deployment_id: deploymentId } }, headers: { "Idempotency-Key": idem } })), {
    success: "Submitted for approval",
    onSuccess: refresh,
  });
  const execute = useApiMutation((_: void, idem) => run(api.POST("/api/v1/deployments/{deployment_id}/execute", { params: { path: { deployment_id: deploymentId } }, headers: { "Idempotency-Key": idem } })), {
    toastError: false,
    success: "Execution queued — the worker will re-verify everything before it runs",
    onSuccess: async (job) => {
      setDialog(null);
      setPolling(true);
      track(job, `Deploy ${shortId(deploymentId)}`, `/deployments/${deploymentId}`);
      await refresh();
    },
  });
  const reconcile = useApiMutation((_: void, idem) => run(api.POST("/api/v1/deployments/{deployment_id}/reconcile", { params: { path: { deployment_id: deploymentId } }, headers: { "Idempotency-Key": idem } })), {
    toastError: false,
    success: "Reconciliation queued",
    onSuccess: async (job) => {
      setReconcileOpen(false);
      setPolling(true);
      track(job, `Reconcile ${shortId(deploymentId)}`, `/deployments/${deploymentId}`);
      await refresh();
    },
  });

  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ApiErrorPanel error={q.error} title="Could not load the deployment" />;
  const d = q.data;
  const production = d.org_type === "production";
  const policy = org.data?.policy;
  const status = d.status;
  const isRequester = d.requested_by === me.id;
  const selfApprovalDenied = isRequester && (production || policy?.allow_self_approval === false);
  const facts: BindingFacts = {
    deploymentId: d.id,
    packageChecksum: d.package_checksum,
    sfOrgId: d.sf_org_id,
    orgType: d.org_type,
    connectionLabel: conns.label(d.connection_id),
    orgName: connection.data?.org_name ?? null,
  };
  const canApprove = can("deployments.approve");
  const canRequest = can("deployments.request");
  const canRun = canRunDeployments(role);
  const executeQueued = isApiError(execute.error) && execute.error.code === "EXECUTION_ALREADY_QUEUED";
  const activeJobId = d.job_id && (status === "approved" || status === "deploying") ? d.job_id : null;

  return (
    <>
      <PageHeader
        title={`Deployment ${shortId(d.id)}`}
        crumbs={[{ label: "Deployments", href: "/deployments" }, { label: shortId(d.id) }]}
        badges={
          <>
            <StatusBadge status={status} />
            <EnvironmentBadge orgType={d.org_type} />
          </>
        }
        actions={
          <>
            {status === "draft" && canRequest ? (
              <Button variant="primary" icon={<Send aria-hidden className="h-4 w-4" />} loading={submit.isPending} onClick={() => submit.mutate()}>
                Submit for approval
              </Button>
            ) : null}
            {status === "pending_approval" && canApprove ? (
              <>
                <Button variant="primary" icon={<CheckCircle2 aria-hidden className="h-4 w-4" />} disabled={selfApprovalDenied} onClick={() => setDialog("approve")}>
                  Approve
                </Button>
                <Button variant="danger-outline" icon={<XCircle aria-hidden className="h-4 w-4" />} onClick={() => setDialog("reject")}>
                  Reject
                </Button>
              </>
            ) : null}
            {status === "approved" && canApprove ? (
              <Button variant="danger-outline" icon={<Ban aria-hidden className="h-4 w-4" />} onClick={() => setDialog("revoke")}>
                Revoke approval
              </Button>
            ) : null}
            {status === "approved" && canRun ? (
              <Button variant={production ? "danger" : "primary"} icon={<Play aria-hidden className="h-4 w-4" />} onClick={() => setDialog("execute")}>
                Execute
              </Button>
            ) : null}
            {status === "deploying" && canRun ? (
              <Button icon={<RefreshCw aria-hidden className="h-4 w-4" />} onClick={() => setReconcileOpen(true)}>
                Reconcile
              </Button>
            ) : null}
          </>
        }
      />

      <div className="space-y-6">
        {production ? (
          <Alert tone="danger" title="Production deployment">
            This deployment targets a live production org. It follows validate → approve → quick-deploy of the already-validated job, and agents are never activated automatically.
          </Alert>
        ) : null}
        {status === "pending_approval" && isRequester && canApprove ? (
          <Alert tone="warning" title="You requested this deployment">
            {selfApprovalDenied
              ? "Self-approval is denied here (always for production; by default elsewhere). Ask a different Owner or Admin to approve it."
              : "Your organization's policy allows self-approval for non-production orgs."}
          </Alert>
        ) : null}
        {status === "pending_approval" && !canApprove ? <Alert tone="info">Waiting for an Owner or Admin to approve or reject this deployment.</Alert> : null}
        {status === "draft" && !canRequest ? <Alert tone="info">This draft has not been submitted. Only Architects and Developers can submit it.</Alert> : null}
        {status === "deploying" ? (
          <Alert tone="info" title="Deployment in progress" live>
            This page refreshes automatically. If it appears stuck, a worker may have been lost; use Reconcile to ask Salesforce for the real state instead of retrying blindly.
          </Alert>
        ) : null}

        <ApiErrorPanel error={submit.error} title="Could not submit the deployment" />
        {executeQueued ? <Alert tone="info">An execution is already queued for this deployment.</Alert> : null}

        {activeJobId ? <JobProgress jobId={activeJobId} label="Deployment job" onFinished={() => void refresh()} /> : null}

        {d.failure_code || d.failure_detail ? (
          <Alert tone="danger" title={`Failed${d.failure_code ? `: ${d.failure_code}` : ""}`} live>
            {failureText(d.failure_detail)}
          </Alert>
        ) : null}

        <DeploymentTimeline deployment={d} />
        <BindingCard d={d} connection={connection.data} connectionLabel={conns.label(d.connection_id)} nameOf={nameOf} clientId={connection.data?.client_id} />
        {production ? <ProductionSafeguards d={d} connection={connection.data} policy={policy} /> : null}
        <BlockersCard blockers={d.blockers ?? []} projectId={d.project_id} />
        <ApprovalCard d={d} nameOf={nameOf} />
        <AttemptsCard attempts={d.attempts ?? []} />
      </div>

      {dialog ? (
        <DecisionDialog
          key={dialog}
          kind={dialog}
          open
          onOpenChange={(o) => {
            if (!o) {
              setDialog(null);
              decide.reset();
              execute.reset();
            }
          }}
          facts={facts}
          pending={dialog === "execute" ? execute.isPending : decide.isPending}
          error={dialog === "execute" ? execute.error : decide.error}
          onConfirm={(text) => {
            if (dialog === "execute") execute.mutate();
            else decide.mutate({ kind: dialog, text });
          }}
          extra={
            dialog === "execute" && (d.blockers ?? []).length > 0 ? (
              <Alert tone="warning" title="Known blockers">
                The API currently reports {(d.blockers ?? []).length} blocker{(d.blockers ?? []).length === 1 ? "" : "s"}. The worker will block execution safely unless they are resolved.
              </Alert>
            ) : null
          }
        />
      ) : null}
      <ConfirmDialog
        open={reconcileOpen}
        onOpenChange={(o) => {
          setReconcileOpen(o);
          if (!o) reconcile.reset();
        }}
        title="Reconcile with Salesforce?"
        description="This asks Salesforce for the real state of the in-flight deployment and updates this record. It does not start a new deployment."
        confirmLabel="Reconcile"
        pending={reconcile.isPending}
        error={reconcile.error}
        onConfirm={() => reconcile.mutate()}
      />
    </>
  );
}

function failureText(detail: unknown): string {
  if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string") return detail.message;
  if (typeof detail === "string") return detail;
  return "The deployment did not complete. See the attempts below for details.";
}

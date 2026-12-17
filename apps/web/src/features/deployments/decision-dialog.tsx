"use client";

import { useState, type ReactNode } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { ChecksumView } from "@/components/ChecksumView";
import { EnvironmentBadge } from "@/components/EnvironmentBadge";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/form";

export type DecisionKind = "approve" | "reject" | "revoke" | "execute";

/** The facts an approval / execution is bound to (Doc 1 §7.2, ADR-0008). Restated verbatim in every decision dialog. */
export interface BindingFacts {
  deploymentId: string;
  packageChecksum: string;
  sfOrgId: string;
  orgType: string;
  connectionLabel: string;
  orgName?: string | null | undefined;
}

const COPY: Record<DecisionKind, { title: string; confirm: string; description: string }> = {
  approve: {
    title: "Approve this deployment",
    confirm: "Approve deployment",
    description:
      "Your approval is valid for exactly this deployment, this target org and this package checksum. If any of them changes the approval is void, and the worker re-verifies everything immediately before it runs.",
  },
  reject: {
    title: "Reject this deployment",
    confirm: "Reject deployment",
    description: "The deployment is closed and cannot be executed. The requester must create a new deployment.",
  },
  revoke: {
    title: "Revoke the approval",
    confirm: "Revoke approval",
    description: "The approval is withdrawn and the deployment is closed as failed. It cannot be executed. A new deployment and a new approval are needed.",
  },
  execute: {
    title: "Execute this deployment",
    confirm: "Execute deployment",
    description: "A background worker will re-verify the approval, package checksum, org identity and safeguards, then deploy. It stops safely on any mismatch. Agents are never activated automatically.",
  },
};

/** What the user must type to confirm a production approval/execution. */
export function productionPhrase(facts: Pick<BindingFacts, "orgName" | "sfOrgId">): string {
  return facts.orgName?.trim() || facts.sfOrgId;
}

export function BindingSummary({ facts }: { facts: BindingFacts }) {
  return (
    <section aria-label="What this binds" className="space-y-3 rounded-md border border-line bg-subtle/50 p-4">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-faint">Bound to exactly</h3>
      <dl className="space-y-3 text-sm">
        <div>
          <dt className="text-xs text-muted">Package checksum (SHA-256)</dt>
          <dd className="mt-1">
            <ChecksumView checksum={facts.packageChecksum} variant="block" />
          </dd>
        </div>
      </dl>
      {/* A <dl> may only wrap <dt>/<dd> groups one level deep, so the grid is its own list. */}
      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-xs text-muted">Target org ID</dt>
          <dd className="font-mono text-[13px]" data-testid="binding-org-id">
            {facts.sfOrgId}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Environment</dt>
          <dd className="mt-0.5">
            <EnvironmentBadge orgType={facts.orgType} />
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Connection</dt>
          <dd data-testid="binding-connection">{facts.connectionLabel}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Deployment ID</dt>
          <dd className="font-mono text-[13px]" data-testid="binding-deployment-id">
            {facts.deploymentId}
          </dd>
        </div>
      </dl>
    </section>
  );
}

/**
 * One dialog for approve / reject / revoke / execute. It always restates the binding facts; production approve/execute
 * additionally require typing the org name; reject/revoke require a reason. Validation here is UX only — the API decides.
 */
export function DecisionDialog({
  kind,
  open,
  onOpenChange,
  facts,
  pending,
  error,
  onConfirm,
  extra,
}: {
  kind: DecisionKind;
  open: boolean;
  onOpenChange: (o: boolean) => void;
  facts: BindingFacts;
  pending: boolean;
  error: unknown;
  onConfirm: (text: string) => void;
  extra?: ReactNode;
}) {
  const [text, setText] = useState("");
  const [typed, setTyped] = useState("");
  const copy = COPY[kind];
  const production = facts.orgType === "production";
  const phrase = productionPhrase(facts);
  const needsPhrase = production && (kind === "approve" || kind === "execute");
  const needsReason = kind === "reject" || kind === "revoke";
  const reasonOk = !needsReason || text.trim().length >= 3;
  const phraseOk = !needsPhrase || typed.trim() === phrase;
  const destructive = kind === "reject" || kind === "revoke" || production;

  function handleOpenChange(o: boolean) {
    if (!o) {
      setText("");
      setTyped("");
    }
    onOpenChange(o);
  }

  return (
    <Dialog
      open={open}
      onOpenChange={handleOpenChange}
      title={copy.title}
      description={copy.description}
      size="lg"
      dismissible={!pending}
      footer={
        <>
          <Button variant="ghost" onClick={() => handleOpenChange(false)} disabled={pending}>
            Cancel
          </Button>
          <Button variant={destructive ? "danger" : "primary"} loading={pending} disabled={!reasonOk || !phraseOk} onClick={() => onConfirm(text.trim())}>
            {copy.confirm}
          </Button>
        </>
      }
    >
      <BindingSummary facts={facts} />
      {production && kind !== "reject" ? (
        <Alert tone="danger" title="This targets a PRODUCTION org">
          {kind === "approve"
            ? "You are authorizing a change to a live customer org. Self-approval is never allowed for production."
            : "This will change a live customer org once the worker's pre-flight checks pass."}
        </Alert>
      ) : null}
      {extra}
      {kind === "approve" ? (
        <Field label="Comments (optional)" hint="Recorded with the approval.">
          {(p) => <Textarea {...p} rows={2} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />}
        </Field>
      ) : null}
      {needsReason ? (
        <Field label={kind === "reject" ? "Reason for rejecting" : "Reason for revoking"} required hint="At least 3 characters. Visible to the requester and recorded in the audit log.">
          {(p) => <Textarea {...p} rows={3} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />}
        </Field>
      ) : null}
      {needsPhrase ? (
        <Field label={`Type “${phrase}” to confirm`} required hint="The name of the production org this will change.">
          {(p) => <Input {...p} autoComplete="off" spellCheck={false} value={typed} onChange={(e) => setTyped(e.target.value)} />}
        </Field>
      ) : null}
      <ApiErrorPanel error={error} title={`Could not ${kind} the deployment`} />
    </Dialog>
  );
}

"use client";

import { Check, Minus, UserPlus } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { z } from "zod";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { Alert } from "@/components/ui/alert";
import { ScrollRegion } from "@/components/ui/scroll-region";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader, Facts } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Field, Input, Select, Switch } from "@/components/ui/form";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { Table, TD, TH, THead, TR } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useSession } from "@/features/session/context";
import { api, run, runVoid } from "@/lib/api/client";
import { fieldErrorMap } from "@/lib/api/errors";
import { useApiMutation } from "@/lib/api/hooks";
import { useInvitations, useMembers, useOrganization } from "@/lib/api/queries";
import type { Member } from "@/lib/api/types";
import { formatDate, formatDateTime } from "@/lib/format";
import { PERMISSIONS, PERMISSION_LABELS, ROLES, ROLE_DESCRIPTIONS, can, type Role } from "@/lib/permissions";

const TABS = ["organization", "members", "policy", "roles"] as const;
type TabId = (typeof TABS)[number];

function OrganizationTab() {
  const { orgId, role } = useSession();
  const q = useOrganization();
  if (q.isPending) return <SkeletonBlock rows={3} label="Loading organization" />;
  if (q.isError) return <ApiErrorPanel error={q.error} />;
  const o = q.data;
  return (
    <Card>
      <CardHeader title="Organization profile" />
      <CardBody>
        <Facts
          items={[
            { label: "Name", value: o.name },
            { label: "Slug", value: <code className="font-mono text-xs">{o.slug}</code> },
            { label: "Status", value: <StatusBadge status={o.status} /> },
            { label: "Your role", value: role },
            { label: "Organization ID", value: <code className="font-mono text-xs">{orgId}</code> },
            { label: "Created", value: formatDate(o.created_at) },
          ]}
        />
      </CardBody>
    </Card>
  );
}

const inviteSchema = z.object({ email: z.string().trim().pipe(z.email("Enter a valid email address.")), role: z.enum(ROLES) });

function MembersTab() {
  const { orgId, me, can: canDo } = useSession();
  const manage = canDo("members.manage");
  const members = useMembers();
  const invitations = useInvitations(manage);
  const [email, setEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<Role>("DEVELOPER");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [removing, setRemoving] = useState<Member | null>(null);
  const [revoking, setRevoking] = useState<string | null>(null);
  const path = { org_id: orgId };

  const invite = useApiMutation(
    (v: { email: string; role: Role }, idem) => run(api.POST("/api/v1/organizations/{org_id}/members", { params: { path }, body: v, headers: { "Idempotency-Key": idem } })),
    { toastError: false, success: (i) => `Invitation created for ${i.email}`, invalidate: ["members", "invitations"], onSuccess: () => setEmail("") },
  );
  const patch = useApiMutation(
    (v: { userId: string; role?: Role; status?: "active" | "suspended" }, idem) =>
      run(api.PATCH("/api/v1/organizations/{org_id}/members/{user_id}", { params: { path: { ...path, user_id: v.userId } }, body: { ...(v.role ? { role: v.role } : {}), ...(v.status ? { status: v.status } : {}) }, headers: { "Idempotency-Key": idem } })),
    { success: "Member updated", invalidate: ["members", "dashboard"] },
  );
  const remove = useApiMutation(
    (userId: string, idem) => runVoid(api.DELETE("/api/v1/organizations/{org_id}/members/{user_id}", { params: { path: { ...path, user_id: userId } }, headers: { "Idempotency-Key": idem } })),
    { toastError: false, success: "Member removed", invalidate: ["members"], onSuccess: () => setRemoving(null) },
  );
  const revoke = useApiMutation(
    (id: string, idem) => runVoid(api.DELETE("/api/v1/organizations/{org_id}/invitations/{invitation_id}", { params: { path: { ...path, invitation_id: id } }, headers: { "Idempotency-Key": idem } })),
    { success: "Invitation revoked", invalidate: ["invitations"], onSuccess: () => setRevoking(null) },
  );

  function submit(e: FormEvent) {
    e.preventDefault();
    const parsed = inviteSchema.safeParse({ email, role: inviteRole });
    if (!parsed.success) {
      setErrors({ email: parsed.error.issues[0]?.message ?? "Invalid." });
      return;
    }
    setErrors({});
    invite.mutate(parsed.data, { onError: (err) => setErrors(fieldErrorMap(err)) });
  }

  return (
    <div className="space-y-6">
      {manage ? (
        <Card>
          <CardHeader title="Invite a teammate" description="They join with this role when they sign in with the invited email address." />
          <CardBody>
            <form onSubmit={submit} noValidate className="flex flex-wrap items-start gap-3">
              <Field label="Email" required error={errors["email"]} className="w-72">
                {(p) => <Input {...p} type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="teammate@example.com" />}
              </Field>
              <Field label="Role" className="w-48" error={errors["role"]}>
                {(p) => (
                  <Select {...p} value={inviteRole} onChange={(e) => setInviteRole(e.target.value as Role)}>
                    {ROLES.map((r) => (
                      <option key={r} value={r}>
                        {r}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
              <div className="pt-[22px]">
                <Button type="submit" variant="primary" icon={<UserPlus aria-hidden className="h-4 w-4" />} loading={invite.isPending}>
                  Send invitation
                </Button>
              </div>
            </form>
            <ApiErrorPanel error={invite.error} title="Could not invite" className="mt-3" />
          </CardBody>
        </Card>
      ) : (
        <Alert tone="info">Only Owners and Admins can manage members.</Alert>
      )}

      <Card>
        <CardHeader title="Members" />
        {members.isPending ? (
          <div className="p-5">
            <SkeletonBlock rows={3} label="Loading members" />
          </div>
        ) : members.isError ? (
          <div className="p-5">
            <ApiErrorPanel error={members.error} />
          </div>
        ) : (
          <Table aria-label="Members">
            <THead>
              <tr>
                <TH>Member</TH>
                <TH>Role</TH>
                <TH>Status</TH>
                <TH className="max-sm:hidden">Joined</TH>
                {manage ? <TH>Actions</TH> : null}
              </tr>
            </THead>
            <tbody>
              {members.data.map((m) => (
                <TR key={m.user_id}>
                  <TD>
                    <p className="font-medium">{m.name ?? m.email}</p>
                    {m.name ? <p className="text-xs text-muted">{m.email}</p> : null}
                    {m.user_id === me.id ? <Badge className="mt-1">you</Badge> : null}
                  </TD>
                  <TD>
                    {manage ? (
                      <Select
                        aria-label={`Role for ${m.email}`}
                        className="w-40"
                        value={m.role}
                        disabled={patch.isPending}
                        onChange={(e) => patch.mutate({ userId: m.user_id, role: e.target.value as Role })}
                      >
                        {ROLES.map((r) => (
                          <option key={r} value={r}>
                            {r}
                          </option>
                        ))}
                      </Select>
                    ) : (
                      m.role
                    )}
                  </TD>
                  <TD>
                    <StatusBadge status={m.status} />
                  </TD>
                  <TD className="whitespace-nowrap text-muted max-sm:hidden">{formatDate(m.created_at)}</TD>
                  {manage ? (
                    <TD className="space-x-2 whitespace-nowrap">
                      <Button size="sm" disabled={patch.isPending} onClick={() => patch.mutate({ userId: m.user_id, status: m.status === "active" ? "suspended" : "active" })}>
                        {m.status === "active" ? "Suspend" : "Reactivate"}
                      </Button>
                      <Button size="sm" variant="danger-outline" onClick={() => setRemoving(m)}>
                        Remove
                      </Button>
                    </TD>
                  ) : null}
                </TR>
              ))}
            </tbody>
          </Table>
        )}
      </Card>

      {manage ? (
        <Card>
          <CardHeader title="Pending invitations" />
          {invitations.isPending ? (
            <div className="p-5">
              <SkeletonBlock rows={2} label="Loading invitations" />
            </div>
          ) : invitations.isError ? (
            <div className="p-5">
              <ApiErrorPanel error={invitations.error} />
            </div>
          ) : invitations.data.length === 0 ? (
            <p className="p-5 text-sm text-muted">No pending invitations.</p>
          ) : (
            <Table aria-label="Invitations">
              <THead>
                <tr>
                  <TH>Email</TH>
                  <TH>Role</TH>
                  <TH>Status</TH>
                  <TH className="max-sm:hidden">Expires</TH>
                  <TH>
                    <span className="sr-only">Actions</span>
                  </TH>
                </tr>
              </THead>
              <tbody>
                {invitations.data.map((i) => (
                  <TR key={i.id}>
                    <TD>{i.email}</TD>
                    <TD>{i.role}</TD>
                    <TD>
                      <StatusBadge status={i.status} />
                    </TD>
                    <TD className="text-muted max-sm:hidden">{formatDateTime(i.expires_at)}</TD>
                    <TD>
                      <Button size="sm" variant="danger-outline" onClick={() => setRevoking(i.id)}>
                        Revoke
                      </Button>
                    </TD>
                  </TR>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
      ) : null}

      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(o) => {
          if (!o) {
            setRemoving(null);
            remove.reset();
          }
        }}
        title={`Remove ${removing?.email ?? "member"}?`}
        description="They lose access to this organization immediately. The last Owner cannot be removed."
        confirmLabel="Remove member"
        variant="danger"
        pending={remove.isPending}
        error={remove.error}
        onConfirm={() => removing && remove.mutate(removing.user_id)}
      />
      <ConfirmDialog
        open={revoking !== null}
        onOpenChange={(o) => !o && setRevoking(null)}
        title="Revoke invitation?"
        confirmLabel="Revoke"
        variant="danger"
        pending={revoke.isPending}
        error={revoke.error}
        onConfirm={() => revoking && revoke.mutate(revoking)}
      />
    </div>
  );
}

type PolicyChange = { kind: "prod"; value: boolean } | { kind: "self"; value: boolean };

function PolicyTab() {
  const { orgId, can: canDo } = useSession();
  const org = useOrganization();
  const owner = canDo("policy.manage");
  const [change, setChange] = useState<PolicyChange | null>(null);
  const [hours, setHours] = useState<string | null>(null);
  const [hoursError, setHoursError] = useState<string | undefined>();

  const save = useApiMutation(
    (body: { production_deployments_enabled?: boolean; allow_self_approval?: boolean; validation_freshness_hours?: number }, idem) =>
      run(api.PATCH("/api/v1/organizations/{org_id}/policy", { params: { path: { org_id: orgId } }, body, headers: { "Idempotency-Key": idem } })),
    { toastError: false, success: "Policy updated (recorded in the audit log)", invalidate: ["organization"], onSuccess: () => { setChange(null); setHours(null); } },
  );

  if (org.isPending) return <SkeletonBlock rows={3} label="Loading policy" />;
  if (org.isError) return <ApiErrorPanel error={org.error} />;
  const policy = org.data.policy;
  if (!policy) return <Alert tone="warning">No policy is available for this organization.</Alert>;
  const hoursValue = hours ?? String(policy.validation_freshness_hours);

  function saveHours() {
    const n = Number(hoursValue);
    if (!Number.isInteger(n) || n < 1) {
      setHoursError("Enter a whole number of hours, at least 1.");
      return;
    }
    setHoursError(undefined);
    save.mutate({ validation_freshness_hours: n });
  }

  return (
    <div className="space-y-6">
      {!owner ? <Alert tone="info">Only an Owner can change the tenant policy. You can see the current values.</Alert> : null}
      <Card className={policy.production_deployments_enabled ? "border-danger/50" : undefined}>
        <CardBody className="flex items-start justify-between gap-4">
          <div>
            <h2 id="pol-prod" className="text-[15px] font-semibold">
              Production deployments
            </h2>
            <p className="mt-1 max-w-2xl text-[13px] text-muted">
              When on, approved and validated packages may be deployed to production orgs whose connection is also deploy-enabled. Production deployments still require a fresh check-only validation, tests passing in a
              non-production org, and approval by a different person. Turning it off blocks all production deployments immediately. Changes are audited.
            </p>
            <p className="mt-2">
              <Badge tone={policy.production_deployments_enabled ? "danger" : "neutral"}>{policy.production_deployments_enabled ? "Enabled" : "Disabled"}</Badge>
            </p>
          </div>
          <Switch checked={policy.production_deployments_enabled} label="Production deployments" describedBy="pol-prod" disabled={!owner} onCheckedChange={(v) => setChange({ kind: "prod", value: v })} />
        </CardBody>
      </Card>

      <Card>
        <CardBody className="flex items-start justify-between gap-4">
          <div>
            <h2 id="pol-self" className="text-[15px] font-semibold">
              Allow self-approval (non-production)
            </h2>
            <p className="mt-1 max-w-2xl text-[13px] text-muted">
              When on, a requester with approval rights may approve their own Sandbox / Developer Edition deployment. Self-approval is <strong>always denied for production</strong>, regardless of this setting. Off by default
              (four-eyes principle).
            </p>
            <p className="mt-2">
              <Badge tone={policy.allow_self_approval ? "warning" : "neutral"}>{policy.allow_self_approval ? "Allowed" : "Denied"}</Badge>
            </p>
          </div>
          <Switch checked={policy.allow_self_approval} label="Allow self-approval" describedBy="pol-self" disabled={!owner} onCheckedChange={(v) => setChange({ kind: "self", value: v })} />
        </CardBody>
      </Card>

      <Card>
        <CardBody className="space-y-3">
          <h2 className="text-[15px] font-semibold">Validation freshness window</h2>
          <p className="max-w-2xl text-[13px] text-muted">How recent a successful check-only validation of the exact package must be for a production deployment. Older validations no longer count and must be re-run.</p>
          <div className="flex flex-wrap items-start gap-3">
            <Field label="Hours" error={hoursError} className="w-40">
              {(p) => <Input {...p} type="number" min={1} step={1} inputMode="numeric" disabled={!owner} value={hoursValue} onChange={(e) => setHours(e.target.value)} />}
            </Field>
            {owner ? (
              <div className="pt-[22px]">
                <Button variant="primary" disabled={hours === null || Number(hours) === policy.validation_freshness_hours} loading={save.isPending && change === null} onClick={saveHours}>
                  Save
                </Button>
              </div>
            ) : null}
          </div>
          {change === null ? <ApiErrorPanel error={save.error} title="Could not update the policy" /> : null}
        </CardBody>
      </Card>

      <ConfirmDialog
        open={change !== null}
        onOpenChange={(o) => {
          if (!o) {
            setChange(null);
            save.reset();
          }
        }}
        title={
          change?.kind === "prod"
            ? change.value
              ? "Enable production deployments?"
              : "Disable production deployments?"
            : change?.value
              ? "Allow self-approval?"
              : "Deny self-approval?"
        }
        confirmLabel={change?.value ? (change.kind === "prod" ? "Enable production deployments" : "Allow self-approval") : "Disable"}
        variant={change?.value && change.kind === "prod" ? "danger" : "primary"}
        {...(change?.kind === "prod" && change.value ? { typedConfirmation: "ENABLE PRODUCTION" } : {})}
        pending={save.isPending}
        error={save.error}
        onConfirm={() => {
          if (!change) return;
          save.mutate(change.kind === "prod" ? { production_deployments_enabled: change.value } : { allow_self_approval: change.value });
        }}
      >
        {change?.kind === "prod" && change.value ? (
          <Alert tone="danger" title="Consequence">
            Your organization will be able to deploy to live customer Salesforce orgs (after per-connection enablement, validation, tests and a separate approver). A persistent banner will remind every user.
          </Alert>
        ) : change?.kind === "prod" ? (
          <p className="text-sm text-muted">All production deployments are blocked immediately, including approved ones.</p>
        ) : change?.value ? (
          <Alert tone="warning" title="Consequence">
            Requesters with approval rights can approve their own non-production deployments. Production stays four-eyes.
          </Alert>
        ) : (
          <p className="text-sm text-muted">Every deployment will need a second person to approve it.</p>
        )}
      </ConfirmDialog>
    </div>
  );
}

function RolesTab() {
  const { role } = useSession();
  return (
    <Card>
      <CardHeader title="Role & permission matrix" description="Reference only. The API enforces every permission on every request; the interface merely hides what you cannot do." />
      <ScrollRegion label="Permissions granted to each role" className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-sm">
          <caption className="sr-only">Permissions granted to each role</caption>
          <thead className="border-b border-line bg-subtle/60">
            <tr>
              <th scope="col" className="px-4 py-2.5 text-xs font-semibold uppercase tracking-wide text-muted">
                Permission
              </th>
              {ROLES.map((r) => (
                <th key={r} scope="col" className="px-3 py-2.5 text-center text-xs font-semibold uppercase tracking-wide text-muted">
                  {r}
                  {r === role ? <span className="sr-only"> (your role)</span> : null}
                  {r === role ? <span aria-hidden className="ml-1 text-accent-fg">●</span> : null}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {PERMISSIONS.map((p) => (
              <tr key={p} className="border-b border-line last:border-0">
                <th scope="row" className="px-4 py-2.5 text-left font-normal">
                  {PERMISSION_LABELS[p]} <code className="ml-1 font-mono text-[11px] text-faint">{p}</code>
                </th>
                {ROLES.map((r) => (
                  <td key={r} className="px-3 py-2.5 text-center">
                    {can(r, p) ? (
                      <>
                        <Check aria-hidden className="mx-auto h-4 w-4 text-ok-soft-ink" />
                        <span className="sr-only">Allowed</span>
                      </>
                    ) : (
                      <>
                        <Minus aria-hidden className="mx-auto h-4 w-4 text-faint" />
                        <span className="sr-only">Not allowed</span>
                      </>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollRegion>
      <CardBody>
        <ul className="grid gap-2 text-[13px] sm:grid-cols-2">
          {ROLES.map((r) => (
            <li key={r}>
              <span className="font-semibold">{r}</span> — <span className="text-muted">{ROLE_DESCRIPTIONS[r]}</span>
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}

export function SettingsView() {
  const router = useRouter();
  const params = useSearchParams();
  const p = params.get("tab");
  const tab: TabId = (TABS as readonly string[]).includes(p ?? "") ? (p as TabId) : "organization";
  return (
    <>
      <PageHeader title="Settings" description="Organization profile, members, tenant policy and the role reference." />
      <Tabs value={tab} onValueChange={(v) => router.replace(`/settings?tab=${v}`, { scroll: false })}>
        <TabsList aria-label="Settings sections">
          <TabsTrigger value="organization">Organization</TabsTrigger>
          <TabsTrigger value="members">Members &amp; invitations</TabsTrigger>
          <TabsTrigger value="policy">Tenant policy</TabsTrigger>
          <TabsTrigger value="roles">Roles</TabsTrigger>
        </TabsList>
        <TabsContent value="organization">
          <OrganizationTab />
        </TabsContent>
        <TabsContent value="members">
          <MembersTab />
        </TabsContent>
        <TabsContent value="policy">
          <PolicyTab />
        </TabsContent>
        <TabsContent value="roles">
          <RolesTab />
        </TabsContent>
      </Tabs>
    </>
  );
}

import type { OrgType } from "@/lib/api/types";
import { humanize } from "@/lib/format";

export type Tone = "neutral" | "info" | "success" | "warning" | "danger" | "accent";
export type StatusIcon = "check" | "x" | "alert" | "clock" | "spinner" | "dot" | "ban" | "pause" | "pencil" | "eye";

export interface StatusMeta {
  label: string;
  tone: Tone;
  icon: StatusIcon;
  /** True while the thing is actively in flight (UI may animate / poll). */
  active?: boolean;
}

/**
 * ONE mapping for every status string the API can return (connections, projects, requirements, specs, packages,
 * validation/test runs, deployments, attempts, jobs, memberships, invitations, snapshots, checks, readiness…).
 * The same word means the same thing everywhere ("failed" is always danger). Unknown values fall back to neutral.
 */
export const STATUS_META = {
  // connection
  connected: { label: "Connected", tone: "success", icon: "check" },
  expired: { label: "Expired", tone: "warning", icon: "clock" },
  revoked: { label: "Revoked", tone: "danger", icon: "ban" },
  error: { label: "Error", tone: "danger", icon: "alert" },
  disconnected: { label: "Disconnected", tone: "neutral", icon: "ban" },
  // project / requirement / spec / package
  draft: { label: "Draft", tone: "neutral", icon: "pencil" },
  in_design: { label: "In design", tone: "info", icon: "pencil" },
  design_approved: { label: "Design approved", tone: "success", icon: "check" },
  generated: { label: "Generated", tone: "info", icon: "check" },
  validated: { label: "Validated", tone: "success", icon: "check" },
  tested: { label: "Tested", tone: "success", icon: "check" },
  pending_approval: { label: "Pending approval", tone: "warning", icon: "clock" },
  deployed: { label: "Deployed", tone: "success", icon: "check" },
  failed: { label: "Failed", tone: "danger", icon: "x" },
  analyzed: { label: "Analyzed", tone: "success", icon: "check" },
  in_review: { label: "In review", tone: "warning", icon: "eye" },
  approved: { label: "Approved", tone: "success", icon: "check" },
  superseded: { label: "Superseded", tone: "neutral", icon: "ban" },
  valid: { label: "Valid", tone: "success", icon: "check" },
  invalid: { label: "Invalid", tone: "danger", icon: "x" },
  // runs / attempts / jobs / deployments
  queued: { label: "Queued", tone: "neutral", icon: "clock", active: true },
  running: { label: "Running", tone: "info", icon: "spinner", active: true },
  passed: { label: "Passed", tone: "success", icon: "check" },
  completed: { label: "Completed", tone: "success", icon: "check" },
  cancelled: { label: "Cancelled", tone: "neutral", icon: "ban" },
  rejected: { label: "Rejected", tone: "danger", icon: "x" },
  deploying: { label: "Deploying", tone: "info", icon: "spinner", active: true },
  succeeded: { label: "Succeeded", tone: "success", icon: "check" },
  blocked: { label: "Blocked", tone: "danger", icon: "ban" },
  // membership / invitation / org
  active: { label: "Active", tone: "success", icon: "check" },
  suspended: { label: "Suspended", tone: "warning", icon: "pause" },
  pending: { label: "Pending", tone: "warning", icon: "clock" },
  accepted: { label: "Accepted", tone: "success", icon: "check" },
  // snapshot / readiness
  complete: { label: "Complete", tone: "success", icon: "check" },
  partial: { label: "Partial", tone: "warning", icon: "alert" },
  ready: { label: "Ready", tone: "success", icon: "check" },
  not_detected: { label: "Not detected", tone: "warning", icon: "alert" },
  unknown: { label: "Unknown", tone: "neutral", icon: "dot" },
  // checks / severities
  pass: { label: "Pass", tone: "success", icon: "check" },
  warn: { label: "Warning", tone: "warning", icon: "alert" },
  fail: { label: "Fail", tone: "danger", icon: "x" },
  warning: { label: "Warning", tone: "warning", icon: "alert" },
  info: { label: "Info", tone: "info", icon: "dot" },
  // templates
  deprecated: { label: "Deprecated", tone: "warning", icon: "alert" },
  disabled: { label: "Disabled", tone: "neutral", icon: "ban" },
  unverified: { label: "Unverified", tone: "warning", icon: "alert" },
  cli_verified: { label: "CLI verified", tone: "success", icon: "check" },
  // approvals
  skipped: { label: "Skipped", tone: "neutral", icon: "dot" },
} as const satisfies Record<string, StatusMeta>;

export type KnownStatus = keyof typeof STATUS_META;

export function isKnownStatus(s: string): s is KnownStatus {
  return Object.prototype.hasOwnProperty.call(STATUS_META, s);
}

export function statusMeta(status: string): StatusMeta {
  const key = status.toLowerCase();
  if (isKnownStatus(key)) return STATUS_META[key];
  return { label: humanize(status), tone: "neutral", icon: "dot" };
}

export function isActiveStatus(status: string): boolean {
  return statusMeta(status).active === true;
}

export interface EnvMeta {
  label: string;
  tone: "prod" | "sandbox" | "dev";
  description: string;
}

export const ENV_META: Record<OrgType, EnvMeta> = {
  production: {
    label: "Production",
    tone: "prod",
    description: "A live customer org. Deployments here are high-risk and require extra safeguards.",
  },
  sandbox: { label: "Sandbox", tone: "sandbox", description: "A Salesforce sandbox org. Safe for testing and direct deploys." },
  developer_edition: {
    label: "Developer Edition",
    tone: "dev",
    description: "A Salesforce Developer Edition org. Safe for testing and direct deploys.",
  },
};

export function envMeta(orgType: string): EnvMeta {
  if (orgType === "production" || orgType === "sandbox" || orgType === "developer_edition") return ENV_META[orgType];
  return { label: humanize(orgType), tone: "dev", description: "Unrecognised environment type." };
}

/** Pipeline order of a project, for the stepper. */
export const PROJECT_STAGES = [
  "draft",
  "in_design",
  "design_approved",
  "generated",
  "validated",
  "tested",
  "pending_approval",
  "deployed",
] as const;

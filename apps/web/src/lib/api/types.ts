import type { components } from "./schema";

type S = components["schemas"];

export type OrgType = S["OrgType"];
export type ConnectionStatus = S["ConnectionStatus"];
export type MembershipStatus = S["MembershipStatus"];
export type ProjectStatus = S["ProjectStatus"];
export type SpecStatus = S["SpecStatus"];
export type Role = S["Role"];

export type Me = S["MeOut"];
export type Membership = S["MembershipOut"];
export type Organization = S["OrganizationOut"];
export type Policy = S["PolicyOut"];
export type Member = S["MemberOut"];
export type Invitation = S["InvitationOut"];

export type Client = S["ClientOut"];
export type Connection = S["ConnectionOut"];
export type Snapshot = S["SnapshotOut"];

export type Project = S["ProjectOut"];
export type RequirementSummary = S["RequirementSummary"];
export type Requirement = S["RequirementOut"];
export type SpecSummary = S["SpecSummary"];
export type Spec = S["SpecOut"];
export type Finding = S["Finding"];
export type GenerationRun = S["GenerationRunOut"];
export type Package = S["PackageOut"];
export type PackageFile = S["FileOut"];
export type Template = S["TemplateOut"];
export type ValidationRun = S["ValidationRunOut"];
export type TestCase = S["TestCaseOut"];
export type TestRun = S["TestRunOut"];

export type Deployment = S["DeploymentOut"];
export type DeploymentDetail = S["DeploymentDetail"];
export type DeploymentCard = S["DeploymentCard"];
export type Approval = S["ApprovalOut"];
export type Attempt = S["AttemptOut"];
export type Component = S["ComponentOut"];
export type Blocker = S["Blocker"];

export type Job = S["JobOut"];
export type JobEvent = S["JobEventOut"];
export type AuditEvent = S["AuditEventOut"];
export type Dashboard = S["Dashboard"];
export type ActivityItem = S["ActivityItem"];

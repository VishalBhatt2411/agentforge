"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { useSession } from "@/features/session/context";
import { api, run } from "./client";
import { orgKey, useOrgQuery } from "./hooks";
import type { OrgType, ProjectStatus } from "./types";

const ACTIVE_JOB = new Set(["queued", "running"]);
export const isJobActive = (status: string | undefined): boolean => status !== undefined && ACTIVE_JOB.has(status);

/** Poll interval helper: fast while something is in flight, otherwise off. */
export const pollWhile = (active: boolean, ms = 2500): number | false => (active ? ms : false);

// ── organization & dashboard ──────────────────────────────────────────────────────────────────────────────────
export function useOrganization() {
  const { orgId } = useSession();
  return useOrgQuery(["organization"], () => run(api.GET("/api/v1/organizations/{org_id}", { params: { path: { org_id: orgId } } })));
}

export function useDashboard(refetchInterval: number | false = false) {
  return useOrgQuery(["dashboard"], () => run(api.GET("/api/v1/dashboard")), { refetchInterval, staleTime: 5_000 });
}

export function useMembers() {
  const { orgId } = useSession();
  return useOrgQuery(["members"], () => run(api.GET("/api/v1/organizations/{org_id}/members", { params: { path: { org_id: orgId } } })));
}

export function useInvitations(enabled: boolean) {
  const { orgId } = useSession();
  return useOrgQuery(["invitations"], () => run(api.GET("/api/v1/organizations/{org_id}/invitations", { params: { path: { org_id: orgId } } })), { enabled });
}

// ── clients & connections ─────────────────────────────────────────────────────────────────────────────────────
export function useClients() {
  const { orgId } = useSession();
  return useInfiniteQuery({
    queryKey: orgKey(orgId, "clients"),
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => run(api.GET("/api/v1/clients", { params: { query: { limit: 50, ...(pageParam ? { cursor: pageParam } : {}) } } })),
    getNextPageParam: (last) => last.next_cursor ?? null,
    staleTime: 15_000,
  });
}

export function useClient(clientId: string) {
  return useOrgQuery(["clients", clientId], () => run(api.GET("/api/v1/clients/{client_id}", { params: { path: { client_id: clientId } } })));
}

export function useConnections(opts: { clientId?: string; includeDisconnected?: boolean } = {}) {
  return useOrgQuery(["connections", opts.clientId ?? "all", opts.includeDisconnected ?? false], () =>
    run(
      api.GET("/api/v1/salesforce/connections", {
        params: { query: { ...(opts.clientId ? { client_id: opts.clientId } : {}), include_disconnected: opts.includeDisconnected ?? false } },
      }),
    ),
  );
}

export function useConnection(id: string | undefined) {
  return useOrgQuery(
    ["connection", id],
    () => run(api.GET("/api/v1/salesforce/connections/{connection_id}", { params: { path: { connection_id: id ?? "" } } })),
    { enabled: Boolean(id) },
  );
}

export function useInventory(connectionId: string, enabled = true) {
  return useOrgQuery(
    ["inventory", connectionId],
    () => run(api.GET("/api/v1/salesforce/connections/{connection_id}/inventory", { params: { path: { connection_id: connectionId } } })),
    { enabled, staleTime: 30_000 },
  );
}

// ── projects ──────────────────────────────────────────────────────────────────────────────────────────────────
export function useProjects(filters: { clientId?: string; status?: ProjectStatus } = {}) {
  const { orgId } = useSession();
  return useInfiniteQuery({
    queryKey: orgKey(orgId, "projects", filters.clientId ?? "", filters.status ?? ""),
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      run(
        api.GET("/api/v1/projects", {
          params: {
            query: {
              limit: 50,
              ...(filters.clientId ? { client_id: filters.clientId } : {}),
              ...(filters.status ? { status: filters.status } : {}),
              ...(pageParam ? { cursor: pageParam } : {}),
            },
          },
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? null,
    staleTime: 15_000,
  });
}

export function useProject(projectId: string, refetchInterval: number | false = false) {
  return useOrgQuery(["project", projectId], () => run(api.GET("/api/v1/projects/{project_id}", { params: { path: { project_id: projectId } } })), {
    refetchInterval,
  });
}

export function useRequirements(projectId: string) {
  return useOrgQuery(["requirements", projectId], () => run(api.GET("/api/v1/projects/{project_id}/requirements", { params: { path: { project_id: projectId } } })));
}

export function useRequirement(id: string | undefined, refetchInterval: number | false = false) {
  return useOrgQuery(
    ["requirement", id],
    () => run(api.GET("/api/v1/requirements/{requirement_id}", { params: { path: { requirement_id: id ?? "" } } })),
    { enabled: Boolean(id), refetchInterval },
  );
}

export function useSpecs(projectId: string) {
  return useOrgQuery(["specs", projectId], () => run(api.GET("/api/v1/projects/{project_id}/specs", { params: { path: { project_id: projectId } } })));
}

export function useSpec(id: string | undefined) {
  return useOrgQuery(["spec", id], () => run(api.GET("/api/v1/specs/{spec_id}", { params: { path: { spec_id: id ?? "" } } })), { enabled: Boolean(id) });
}

export function useGenerationRuns(projectId: string, refetchInterval: number | false = false) {
  return useOrgQuery(
    ["generation-runs", projectId],
    () => run(api.GET("/api/v1/projects/{project_id}/generation-runs", { params: { path: { project_id: projectId } } })),
    { refetchInterval },
  );
}

export function usePackages(projectId: string) {
  return useOrgQuery(["packages", projectId], () => run(api.GET("/api/v1/projects/{project_id}/packages", { params: { path: { project_id: projectId } } })));
}

export function usePackage(id: string | undefined) {
  return useOrgQuery(["package", id], () => run(api.GET("/api/v1/packages/{package_id}", { params: { path: { package_id: id ?? "" } } })), { enabled: Boolean(id) });
}

export function useTemplates() {
  return useOrgQuery(["templates"], () => run(api.GET("/api/v1/templates")), { staleTime: 5 * 60_000 });
}

export function useValidations(packageId: string | undefined, refetchInterval: ((d: unknown) => number | false) | number | false = false) {
  return useOrgQuery(
    ["validations", packageId],
    () => run(api.GET("/api/v1/packages/{package_id}/validations", { params: { path: { package_id: packageId ?? "" } } })),
    { enabled: Boolean(packageId), refetchInterval },
  );
}

export function useTestRuns(packageId: string | undefined, refetchInterval: ((d: unknown) => number | false) | number | false = false) {
  return useOrgQuery(
    ["test-runs", packageId],
    () => run(api.GET("/api/v1/packages/{package_id}/test-runs", { params: { path: { package_id: packageId ?? "" } } })),
    { enabled: Boolean(packageId), refetchInterval },
  );
}

export function useTestCases(specId: string | undefined) {
  return useOrgQuery(["test-cases", specId], () => run(api.GET("/api/v1/specs/{spec_id}/tests", { params: { path: { spec_id: specId ?? "" } } })), {
    enabled: Boolean(specId),
  });
}

// ── deployments ───────────────────────────────────────────────────────────────────────────────────────────────
export function useDeployments(status?: string, refetchInterval: number | false = false) {
  return useOrgQuery(
    ["deployments", status ?? "all"],
    () => run(api.GET("/api/v1/deployments", { params: { query: { limit: 200, ...(status ? { status } : {}) } } })),
    { refetchInterval },
  );
}

export function useProjectDeployments(projectId: string) {
  return useOrgQuery(["deployments", "project", projectId], () =>
    run(api.GET("/api/v1/projects/{project_id}/deployments", { params: { path: { project_id: projectId } } })),
  );
}

export function useDeployment(id: string, refetchInterval: number | false | ((d: unknown) => number | false) = false) {
  return useOrgQuery(
    ["deployment", id],
    () => run(api.GET("/api/v1/deployments/{deployment_id}", { params: { path: { deployment_id: id } } })),
    { refetchInterval, staleTime: 3_000 },
  );
}

// ── jobs & audit ──────────────────────────────────────────────────────────────────────────────────────────────
export function useJob(id: string | undefined | null, poll = true) {
  return useOrgQuery(["job", id], () => run(api.GET("/api/v1/jobs/{job_id}", { params: { path: { job_id: id ?? "" } } })), {
    enabled: Boolean(id),
    staleTime: 1_000,
    refetchInterval: poll ? (d: unknown) => (isJobStatusActive(d) ? 2000 : false) : false,
  });
}

function isJobStatusActive(d: unknown): boolean {
  if (typeof d !== "object" || d === null) return true; // first fetch not yet back: keep polling
  const s = (d as { status?: unknown }).status;
  return typeof s === "string" && isJobActive(s);
}

export function useJobEvents(id: string | undefined | null, active: boolean) {
  return useOrgQuery(["job-events", id], () => run(api.GET("/api/v1/jobs/{job_id}/events", { params: { path: { job_id: id ?? "" } } })), {
    enabled: Boolean(id),
    staleTime: 1_000,
    refetchInterval: pollWhile(active, 2500),
  });
}

export function useAuditEvents(filters: { eventType?: string }) {
  const { orgId, can } = useSession();
  return useInfiniteQuery({
    queryKey: orgKey(orgId, "audit", filters.eventType ?? ""),
    initialPageParam: null as string | null,
    enabled: can("audit.read"),
    queryFn: ({ pageParam }) =>
      run(
        api.GET("/api/v1/audit-events", {
          params: { query: { limit: 50, ...(filters.eventType ? { event_type: filters.eventType } : {}), ...(pageParam ? { cursor: pageParam } : {}) } },
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? null,
  });
}

export type { OrgType };

"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, type ReactNode } from "react";
import { ApiErrorPanel } from "@/components/ApiErrorPanel";
import { Button } from "@/components/ui/button";
import { PageSkeleton } from "@/components/ui/skeleton";
import { api, run } from "@/lib/api/client";
import { setActiveOrgId, useStoredOrgId } from "@/lib/api/org-store";
import { isRole } from "@/lib/permissions";
import { Onboarding } from "./onboarding";
import { ME_KEY, SessionContext, buildCan, type SessionValue } from "./context";


export function useMeQuery() {
  return useQuery({ queryKey: ME_KEY, queryFn: () => run(api.GET("/api/v1/auth/me")), staleTime: 60_000 });
}

/** Loads the signed-in user, resolves the active organization + role, and exposes them to the shell. */
export function SessionProvider({ children }: { children: ReactNode }) {
  const me = useMeQuery();
  const qc = useQueryClient();
  const stored = useStoredOrgId();

  const setOrg = useCallback(
    (id: string) => {
      setActiveOrgId(id);
      void qc.invalidateQueries({ queryKey: ["org"] });
    },
    [qc],
  );

  const active = useMemo(() => me.data?.memberships.filter((m) => m.status === "active") ?? [], [me.data]);
  const membership = active.find((m) => m.organization_id === stored) ?? active[0];
  // The API client reads the active organization from the store, so the store must hold the resolved membership
  // (first visit: nothing stored yet) before any tenant-scoped query is allowed to run.
  const storeInSync = !membership || membership.organization_id === stored;
  useEffect(() => {
    if (membership && !storeInSync) setActiveOrgId(membership.organization_id);
  }, [membership, storeInSync]);

  const value = useMemo<SessionValue | null>(() => {
    if (!me.data || !membership || !isRole(membership.role)) return null;
    return {
      me: me.data,
      memberships: active,
      membership,
      orgId: membership.organization_id,
      orgName: membership.organization_name,
      role: membership.role,
      setOrg,
      can: buildCan(membership.role),
    };
  }, [me.data, active, membership, setOrg]);

  if (me.isPending) {
    return (
      <div className="mx-auto max-w-5xl p-8">
        <PageSkeleton />
      </div>
    );
  }
  if (me.isError) {
    return (
      <main id="main" tabIndex={-1} className="mx-auto max-w-lg space-y-4 p-8">
        <ApiErrorPanel error={me.error} title="Could not load your profile" />
        <Button variant="primary" onClick={() => void me.refetch()}>
          Retry
        </Button>
      </main>
    );
  }
  if (!value) return <Onboarding me={me.data} />;
  if (!storeInSync) {
    return (
      <div className="mx-auto max-w-5xl p-8">
        <PageSkeleton />
      </div>
    );
  }

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

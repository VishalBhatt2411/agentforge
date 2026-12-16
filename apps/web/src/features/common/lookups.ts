"use client";

import { useMemo } from "react";
import { useClients, useConnections, useMembers, useProjects } from "@/lib/api/queries";
import { shortId } from "@/lib/format";

/** id → display name maps so list views can show names without N+1 requests. Falls back to a short id. */
export function useProjectLookup() {
  const q = useProjects();
  const map = useMemo(() => {
    const m = new Map<string, string>();
    for (const p of q.data?.pages.flatMap((pg) => pg.items) ?? []) m.set(p.id, p.name);
    return m;
  }, [q.data]);
  return (id: string) => map.get(id) ?? `Project ${shortId(id)}`;
}

export function useConnectionLookup() {
  const q = useConnections({ includeDisconnected: true });
  const map = useMemo(() => new Map((q.data ?? []).map((c) => [c.id, c] as const)), [q.data]);
  return {
    label: (id: string) => map.get(id)?.label ?? `Connection ${shortId(id)}`,
    get: (id: string) => map.get(id),
  };
}

export function useClientLookup() {
  const q = useClients();
  const map = useMemo(() => {
    const m = new Map<string, string>();
    for (const c of q.data?.pages.flatMap((pg) => pg.items) ?? []) m.set(c.id, c.name);
    return m;
  }, [q.data]);
  return (id: string) => map.get(id) ?? `Client ${shortId(id)}`;
}

/** user id → display name (from the org's member list). */
export function useMemberLookup() {
  const q = useMembers();
  const map = useMemo(() => new Map((q.data ?? []).map((m) => [m.user_id, m] as const)), [q.data]);
  return (id: string | null | undefined): string => {
    if (!id) return "—";
    const m = map.get(id);
    return m ? (m.name ?? m.email) : `User ${shortId(id)}`;
  };
}

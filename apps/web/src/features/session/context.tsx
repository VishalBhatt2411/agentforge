"use client";

import { createContext, useContext } from "react";
import type { Membership, Me } from "@/lib/api/types";
import { can, type Permission, type Role } from "@/lib/permissions";

export interface SessionValue {
  me: Me;
  memberships: Membership[];
  membership: Membership;
  orgId: string;
  orgName: string;
  role: Role;
  setOrg: (orgId: string) => void;
  /** UI hint only (hide/disable). The API is the authority. */
  can: (p: Permission) => boolean;
}

export const ME_KEY = ["me"] as const;

export const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const v = useContext(SessionContext);
  if (!v) throw new Error("useSession must be used inside the authenticated app shell");
  return v;
}

export function buildCan(role: Role): (p: Permission) => boolean {
  return (p) => can(role, p);
}

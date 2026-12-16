"use client";

import type { ReactNode } from "react";
import { useSession } from "@/features/session/context";
import type { Permission } from "@/lib/permissions";

/**
 * Hides or replaces UI the current role cannot use. This is a usability affordance only —
 * the API enforces every permission on every request (frontend hiding is never authorization).
 */
export function PermissionGate({ permission, children, fallback = null }: { permission: Permission; children: ReactNode; fallback?: ReactNode }) {
  const { can } = useSession();
  return <>{can(permission) ? children : fallback}</>;
}

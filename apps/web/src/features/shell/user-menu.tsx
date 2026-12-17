"use client";

import { LogOut } from "lucide-react";
import { useState } from "react";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/components/ui/dropdown";
import { useSession } from "@/features/session/context";
import { initials } from "@/lib/format";
import { RoleChip } from "./role-chip";

export function UserMenu() {
  const { me, role } = useSession();
  const [busy, setBusy] = useState(false);
  const label = me.name ?? me.email;

  async function signOut() {
    setBusy(true);
    try {
      await fetch("/api/auth/logout", { method: "POST", headers: { "X-Requested-With": "agentforge" }, credentials: "same-origin" });
    } finally {
      window.location.assign("/login");
    }
  }

  return (
    <Menu>
      <MenuTrigger className="flex shrink-0 items-center gap-2 rounded-md p-1 hover:bg-subtle">
        <span className="sr-only">Account menu for {label}.</span>
        <span aria-hidden className="flex h-8 w-8 items-center justify-center rounded-full bg-accent-soft text-xs font-semibold text-accent-soft-ink">
          {initials(label)}
        </span>
        <span className="hidden md:inline-flex">
          <RoleChip role={role} />
        </span>
      </MenuTrigger>
      <MenuContent align="end" className="min-w-64">
        <MenuLabel>Signed in as</MenuLabel>
        <div className="px-3 pb-2">
          <p className="truncate text-sm font-medium text-ink">{me.name ?? me.email}</p>
          {me.name ? <p className="truncate text-xs text-muted">{me.email}</p> : null}
          <div className="mt-1.5">
            <RoleChip role={role} />
          </div>
        </div>
        <MenuSeparator />
        <MenuItem disabled={busy} onSelect={() => void signOut()}>
          <LogOut aria-hidden className="h-4 w-4" /> Sign out
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}

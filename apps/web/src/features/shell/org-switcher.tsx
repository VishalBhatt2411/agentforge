"use client";

import { Building2, Check, ChevronsUpDown } from "lucide-react";
import { useRouter } from "next/navigation";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger } from "@/components/ui/dropdown";
import { useSession } from "@/features/session/context";

export function OrgSwitcher() {
  const { memberships, orgId, orgName, setOrg } = useSession();
  const router = useRouter();
  return (
    <Menu>
      <MenuTrigger
        aria-label={`Organization: ${orgName}. Switch organization`}
        className="flex h-9 min-w-0 max-w-56 shrink items-center gap-2 rounded-md border border-line bg-surface px-2.5 text-sm font-medium text-ink shadow-sm hover:bg-subtle sm:px-3"
      >
        <Building2 aria-hidden className="h-4 w-4 shrink-0 text-muted" />
        <span className="truncate">{orgName}</span>
        <ChevronsUpDown aria-hidden className="h-3.5 w-3.5 shrink-0 text-faint" />
      </MenuTrigger>
      <MenuContent align="start" className="min-w-64">
        <MenuLabel>Organizations</MenuLabel>
        {memberships.map((m) => (
          <MenuItem
            key={m.organization_id}
            onSelect={() => {
              if (m.organization_id !== orgId) {
                setOrg(m.organization_id);
                router.push("/");
              }
            }}
          >
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{m.organization_name}</span>
              <span className="block text-xs text-muted">{m.role}</span>
            </span>
            {m.organization_id === orgId ? <Check aria-hidden className="h-4 w-4 text-accent-fg" /> : null}
          </MenuItem>
        ))}
      </MenuContent>
    </Menu>
  );
}

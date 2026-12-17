"use client";

import { Building2, CheckSquare, FolderKanban, LayoutDashboard, ListChecks, Rocket, ScrollText, Settings, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/components/ui/cn";
import { useSession } from "@/features/session/context";
import { useDashboard } from "@/lib/api/queries";
import type { Permission } from "@/lib/permissions";

interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  permission?: Permission;
  badge?: "approvals";
}

const ITEMS: NavItem[] = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/approvals", label: "Approvals", icon: CheckSquare, permission: "deployments.approve", badge: "approvals" },
  { href: "/clients", label: "Clients", icon: Building2 },
  { href: "/projects", label: "Projects", icon: FolderKanban },
  { href: "/deployments", label: "Deployments", icon: Rocket },
  { href: "/jobs", label: "Jobs", icon: ListChecks },
  { href: "/audit", label: "Audit log", icon: ScrollText, permission: "audit.read" },
  { href: "/settings", label: "Settings", icon: Settings },
];

function isActive(pathname: string, href: string): boolean {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

export function Nav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { can } = useSession();
  const dash = useDashboard(10_000);
  const pending = dash.data?.awaiting_my_approval.length ?? 0;
  return (
    <nav aria-label="Primary" className="flex flex-col gap-0.5">
      {ITEMS.filter((i) => !i.permission || can(i.permission)).map((item) => {
        const active = isActive(pathname, item.href);
        const Icon = item.icon;
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
              active ? "bg-accent-soft text-accent-soft-ink" : "text-muted hover:bg-subtle hover:text-ink",
            )}
          >
            <Icon aria-hidden className="h-4 w-4 shrink-0" />
            <span className="flex-1">{item.label}</span>
            {item.badge === "approvals" && pending > 0 ? (
              <span className="rounded-full bg-warn-soft px-2 text-xs font-semibold text-warn-soft-ink">
                {pending}
                <span className="sr-only"> awaiting your approval</span>
              </span>
            ) : null}
          </Link>
        );
      })}
    </nav>
  );
}

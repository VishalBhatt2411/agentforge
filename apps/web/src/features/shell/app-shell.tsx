"use client";

import * as RDialog from "@radix-ui/react-dialog";
import { Menu as MenuIcon, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useOrganization } from "@/lib/api/queries";
import { JobsIndicator } from "./jobs-indicator";
import { Nav } from "./nav";
import { OrgSwitcher } from "./org-switcher";
import { ThemeMenu } from "./theme-menu";
import { UserMenu } from "./user-menu";

const appName = process.env["NEXT_PUBLIC_APP_NAME"] ?? "AgentForge";

function Brand() {
  return (
    <div className="flex items-center gap-2.5 px-3">
      <span aria-hidden className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent text-sm font-bold text-accent-ink">
        A
      </span>
      <span className="text-[15px] font-semibold tracking-tight">{appName}</span>
    </div>
  );
}

function ProductionBanner() {
  const org = useOrganization();
  if (!org.data?.policy?.production_deployments_enabled) return null;
  return (
    <div role="status" className="flex items-center justify-center gap-2 bg-prod px-4 py-1 text-center text-xs font-semibold uppercase tracking-wide text-prod-ink">
      Production deployments are enabled for this organization
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[240px_1fr]">
      <aside className="sticky top-0 hidden h-screen flex-col gap-6 border-r border-line bg-surface py-5 lg:flex">
        <Brand />
        <div className="flex-1 overflow-y-auto px-3">
          <Nav />
        </div>
      </aside>

      <div className="flex min-w-0 flex-col">
        <ProductionBanner />
        <header className="sticky top-0 z-30 flex items-center gap-1.5 border-b border-line bg-surface/95 px-3 py-2.5 backdrop-blur sm:gap-3 sm:px-4">
          <RDialog.Root open={mobileOpen} onOpenChange={setMobileOpen}>
            <RDialog.Trigger aria-label="Open navigation menu" className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md hover:bg-subtle lg:hidden">
              <MenuIcon aria-hidden className="h-5 w-5" />
            </RDialog.Trigger>
            <RDialog.Portal>
              <RDialog.Overlay className="af-fade-in fixed inset-0 z-50 bg-black/40 lg:hidden" />
              <RDialog.Content className="fixed bottom-0 left-0 top-0 z-50 flex w-72 flex-col gap-6 border-r border-line bg-surface py-5 shadow-lg lg:hidden">
                <div className="flex items-center justify-between pr-3">
                  <RDialog.Title className="sr-only">Navigation</RDialog.Title>
                  <RDialog.Description className="sr-only">Main navigation links</RDialog.Description>
                  <Brand />
                  <RDialog.Close aria-label="Close navigation menu" className="rounded-md p-1.5 hover:bg-subtle">
                    <X aria-hidden className="h-4 w-4" />
                  </RDialog.Close>
                </div>
                <div className="flex-1 overflow-y-auto px-3">
                  <Nav onNavigate={() => setMobileOpen(false)} />
                </div>
              </RDialog.Content>
            </RDialog.Portal>
          </RDialog.Root>
          <OrgSwitcher />
          <div className="flex-1" />
          <JobsIndicator />
          <ThemeMenu />
          <UserMenu />
        </header>
        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          {children}
        </main>
      </div>
    </div>
  );
}


"use client";

import type { ReactNode } from "react";
import { SessionProvider } from "@/features/session/session-provider";
import { AppShell } from "./app-shell";

export function AppRoot({ children }: { children: ReactNode }) {
  return (
    <SessionProvider>
      <AppShell>{children}</AppShell>
    </SessionProvider>
  );
}

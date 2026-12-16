import type { ReactNode } from "react";
import { AppRoot } from "@/features/shell/app-root";

export default function AppLayout({ children }: { children: ReactNode }) {
  return <AppRoot>{children}</AppRoot>;
}

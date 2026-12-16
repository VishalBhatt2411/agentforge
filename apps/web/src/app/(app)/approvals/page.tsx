import type { Metadata } from "next";
import { ApprovalsView } from "@/features/deployments/deployments-view";

export const metadata: Metadata = { title: "Approvals" };

export default function ApprovalsPage() {
  return <ApprovalsView />;
}

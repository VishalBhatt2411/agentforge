import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/ui/skeleton";
import { SalesforceCallback } from "@/features/clients/salesforce-callback";

export const metadata: Metadata = { title: "Connecting Salesforce" };

export default function SalesforceCallbackPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <SalesforceCallback />
    </Suspense>
  );
}

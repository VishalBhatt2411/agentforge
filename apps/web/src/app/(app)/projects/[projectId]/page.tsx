import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/ui/skeleton";
import { ProjectWorkspace } from "@/features/projects/workspace";

export const metadata: Metadata = { title: "Project" };

export default async function ProjectPage({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params;
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ProjectWorkspace projectId={projectId} />
    </Suspense>
  );
}

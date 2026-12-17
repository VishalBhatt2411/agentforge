"use client";

import { CopyButton } from "@/components/ui/copy-button";

/** Shows the API request id (for support) with a copy button. */
export function RequestIdChip({ requestId }: { requestId: string | null | undefined }) {
  if (!requestId) return null;
  return (
    <span className="inline-flex max-w-full items-center gap-1 rounded-md border border-line bg-surface px-2 py-0.5 text-xs text-muted">
      <span className="shrink-0">Request ID</span>
      <code className="min-w-0 break-all font-mono text-ink">{requestId}</code>
      <CopyButton value={requestId} label="Copy request ID" />
    </span>
  );
}

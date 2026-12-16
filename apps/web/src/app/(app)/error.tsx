"use client";

import { useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/alert";

/** Per-route error boundary: the shell stays usable while this page recovers. */
export default function RouteError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error("route error", error.digest ?? "", error.name);
  }, [error]);
  return (
    <div className="mx-auto max-w-lg space-y-4 py-12">
      <Alert tone="danger" title="This page failed to render" live>
        An unexpected error occurred. Your data is unaffected.
        {error.digest ? <span className="mt-1 block font-mono text-xs">Reference: {error.digest}</span> : null}
      </Alert>
      <Button variant="primary" onClick={reset}>
        Try again
      </Button>
    </div>
  );
}

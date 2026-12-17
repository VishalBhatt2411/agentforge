"use client";

import { useEffect } from "react";
import { Button } from "@/components/ui/button";

export default function RootError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error("route error", error.digest ?? "", error.name);
  }, [error]);
  return (
    <main id="main" tabIndex={-1} className="mx-auto flex min-h-[60vh] max-w-md flex-col items-center justify-center gap-4 p-6 text-center">
      <h1 className="text-xl font-semibold">Something went wrong</h1>
      <p className="text-sm text-muted">An unexpected error occurred while rendering this page.</p>
      {error.digest ? <code className="text-xs text-faint">Reference: {error.digest}</code> : null}
      <Button variant="primary" onClick={reset}>
        Try again
      </Button>
    </main>
  );
}

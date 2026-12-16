"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { ToastProvider } from "@/components/ui/toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import { isApiError } from "@/lib/api/errors";

let redirecting = false;

/** Session expired/invalid: clear the cookie (so the middleware does not bounce us back) and go to sign-in. */
async function handleUnauthenticated(): Promise<void> {
  if (redirecting || typeof window === "undefined") return;
  redirecting = true;
  try {
    await fetch("/api/auth/logout", {
      method: "POST",
      headers: { "X-Requested-With": "agentforge" },
      credentials: "same-origin",
    });
  } catch {
    /* ignore: we are leaving anyway */
  }
  const next = `${window.location.pathname}${window.location.search}`;
  window.location.assign(`/login?expired=1&next=${encodeURIComponent(next)}`);
}

function onError(error: unknown): void {
  if (isApiError(error) && error.status === 401) void handleUnauthenticated();
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        queryCache: new QueryCache({ onError }),
        mutationCache: new MutationCache({ onError }),
        defaultOptions: {
          queries: {
            staleTime: 15_000,
            gcTime: 5 * 60_000,
            refetchOnWindowFocus: true,
            retry: (count, error) => !(isApiError(error) && error.status >= 400 && error.status < 500) && count < 2,
          },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <ToastProvider>{children}</ToastProvider>
      </TooltipProvider>
    </QueryClientProvider>
  );
}

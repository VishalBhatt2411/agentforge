"use client";

import { useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { useCallback, useRef } from "react";
import { useToast } from "@/components/ui/toast";
import { useSession } from "@/features/session/context";
import { trackJob } from "@/lib/jobs-store";
import { isApiError, toApiError } from "./errors";
import { newIdempotencyKey } from "./client";
import type { Job } from "./types";

export const ORG_ROOT = "org";

/** Query keys are always scoped by organization id so switching org never shows another tenant's cached data. */
export function orgKey(orgId: string, ...parts: unknown[]): QueryKey {
  return [ORG_ROOT, orgId, ...parts];
}

export function useOrgQuery<T>(
  parts: unknown[],
  fn: () => Promise<T>,
  opts: { enabled?: boolean; staleTime?: number; refetchInterval?: number | false | ((data: T | undefined) => number | false) } = {},
) {
  const { orgId } = useSession();
  const { refetchInterval, enabled, staleTime } = opts;
  return useQuery<T, Error>({
    queryKey: orgKey(orgId, ...parts),
    queryFn: fn,
    enabled: enabled ?? true,
    staleTime: staleTime ?? 15_000,
    refetchInterval: typeof refetchInterval === "function" ? (q) => refetchInterval(q.state.data) : (refetchInterval ?? false),
    refetchIntervalInBackground: false,
  });
}

/** Invalidate org-scoped queries by key prefix: `invalidate("projects")`, `invalidate("deployments", id)`. */
export function useInvalidate() {
  const qc = useQueryClient();
  const { orgId } = useSession();
  return useCallback(
    (...parts: unknown[]) => qc.invalidateQueries({ queryKey: orgKey(orgId, ...parts) }),
    [qc, orgId],
  );
}

interface MutationOptions<V, R> {
  /** Success toast text (or builder). Omit for silent. */
  success?: string | ((r: R, v: V) => string);
  /** Show errors as a toast. Set false when the caller renders `mutation.error` inline (dialogs/forms). */
  toastError?: boolean;
  onSuccess?: (r: R, v: V) => void | Promise<void>;
  invalidate?: (string | readonly unknown[])[];
}

/**
 * Mutation with a stable Idempotency-Key per user action: the same key is reused when the request is retried after a
 * network/5xx failure, and a fresh one is minted after success or after the server rejected the request (4xx).
 */
export function useApiMutation<V, R>(fn: (vars: V, idempotencyKey: string) => Promise<R>, opts: MutationOptions<V, R> = {}) {
  const toast = useToast();
  const invalidate = useInvalidate();
  const key = useRef<string | null>(null);
  return useMutation<R, Error, V>({
    mutationFn: (vars) => {
      key.current ??= newIdempotencyKey();
      return fn(vars, key.current);
    },
    onSuccess: async (r, v) => {
      key.current = null;
      if (opts.invalidate) {
        await Promise.all(opts.invalidate.map((k) => invalidate(...(typeof k === "string" ? [k] : k))));
      }
      if (opts.success) toast.success(typeof opts.success === "function" ? opts.success(r, v) : opts.success);
      await opts.onSuccess?.(r, v);
    },
    onError: (e) => {
      if (isApiError(e) && e.status >= 400 && e.status < 500) key.current = null;
      if (opts.toastError !== false) toast.error(toApiError(e));
    },
  });
}

/** Track a job the user just started (Jobs drawer + indicator) and refresh job-related data. */
export function useTrackJob() {
  const { orgId } = useSession();
  return useCallback(
    (job: Pick<Job, "id" | "job_type">, label: string, href?: string) => trackJob(orgId, job, label, href),
    [orgId],
  );
}

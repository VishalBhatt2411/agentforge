"use client";

import { useSyncExternalStore } from "react";

/**
 * The API has no "list jobs" endpoint, so the Jobs indicator/drawer tracks the jobs this browser started
 * (id + label + where to look), persisted per organization, and polls each one via GET /jobs/{id}.
 */
export interface TrackedJob {
  id: string;
  jobType: string;
  label: string;
  href?: string;
  startedAt: string;
}

const MAX = 40;
const listeners = new Set<() => void>();
const cache = new Map<string, { raw: string | null; value: TrackedJob[] }>();
const EMPTY: TrackedJob[] = [];

function storageKey(orgId: string): string {
  return `af.jobs.${orgId}`;
}

function isTracked(v: unknown): v is TrackedJob {
  if (typeof v !== "object" || v === null) return false;
  const r = v as Record<string, unknown>;
  return typeof r["id"] === "string" && typeof r["jobType"] === "string" && typeof r["label"] === "string" && typeof r["startedAt"] === "string";
}

export function readTrackedJobs(orgId: string): TrackedJob[] {
  if (typeof window === "undefined") return EMPTY;
  let raw: string | null = null;
  try {
    raw = window.localStorage.getItem(storageKey(orgId));
  } catch {
    return EMPTY;
  }
  const hit = cache.get(orgId);
  if (hit && hit.raw === raw) return hit.value;
  let value: TrackedJob[] = EMPTY;
  if (raw) {
    try {
      const parsed: unknown = JSON.parse(raw);
      if (Array.isArray(parsed)) value = parsed.filter(isTracked);
    } catch {
      value = EMPTY;
    }
  }
  cache.set(orgId, { raw, value });
  return value;
}

function write(orgId: string, jobs: TrackedJob[]): void {
  try {
    window.localStorage.setItem(storageKey(orgId), JSON.stringify(jobs.slice(0, MAX)));
  } catch {
    /* storage unavailable: tracking is best-effort */
  }
  listeners.forEach((l) => l());
}

export function trackJob(orgId: string, job: { id: string; job_type: string }, label: string, href?: string): void {
  const existing = readTrackedJobs(orgId).filter((j) => j.id !== job.id);
  const entry: TrackedJob = { id: job.id, jobType: job.job_type, label, startedAt: new Date().toISOString(), ...(href ? { href } : {}) };
  write(orgId, [entry, ...existing]);
}

export function forgetJob(orgId: string, jobId: string): void {
  write(orgId, readTrackedJobs(orgId).filter((j) => j.id !== jobId));
}

export function clearTrackedJobs(orgId: string): void {
  write(orgId, []);
}

function subscribe(cb: () => void): () => void {
  listeners.add(cb);
  window.addEventListener("storage", cb);
  return () => {
    listeners.delete(cb);
    window.removeEventListener("storage", cb);
  };
}

export function useTrackedJobs(orgId: string | null): TrackedJob[] {
  return useSyncExternalStore(
    subscribe,
    () => (orgId ? readTrackedJobs(orgId) : EMPTY),
    () => EMPTY,
  );
}

export const JOB_TYPE_LABELS: Record<string, string> = {
  "salesforce.discovery": "Org discovery",
  "design.analyze_requirement": "Requirement analysis",
  "design.generate_spec": "Spec generation",
  "generation.generate_artifacts": "Package generation",
  "validation.static": "Static validation",
  "validation.cli": "CLI validation",
  "testing.generate_tests": "Test generation",
  "testing.run_tests": "Agent test run",
  "deployment.validate": "Deployment validation",
  "deployment.execute": "Deployment execution",
  "deployment.reconcile": "Deployment reconcile",
};

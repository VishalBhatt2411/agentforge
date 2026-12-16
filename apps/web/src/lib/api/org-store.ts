"use client";

import { useSyncExternalStore } from "react";

const KEY = "af.activeOrg";
const listeners = new Set<() => void>();
let memory: string | null = null; // fallback when localStorage is unavailable

function read(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function getActiveOrgId(): string | null {
  return read() ?? memory;
}

export function setActiveOrgId(id: string | null): void {
  try {
    if (id) window.localStorage.setItem(KEY, id);
    else window.localStorage.removeItem(KEY);
    memory = null;
  } catch {
    /* storage unavailable (private mode) — the in-memory value below still works for this tab */
    memory = id;
  }
  listeners.forEach((l) => l());
}

function subscribe(cb: () => void): () => void {
  listeners.add(cb);
  const onStorage = (e: StorageEvent) => {
    if (e.key === KEY) cb();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(cb);
    window.removeEventListener("storage", onStorage);
  };
}

export function useStoredOrgId(): string | null {
  return useSyncExternalStore(
    subscribe,
    () => read() ?? memory,
    () => null,
  );
}

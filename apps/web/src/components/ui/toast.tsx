"use client";

import { CircleAlert, CircleCheck, Info, X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { RequestIdChip } from "@/components/RequestIdChip";
import { hintFor, toApiError } from "@/lib/api/errors";
import { cn } from "./cn";

type ToastTone = "success" | "error" | "info";

interface ToastItem {
  id: number;
  tone: ToastTone;
  title: string;
  description?: string | undefined;
  requestId?: string | null | undefined;
  details?: string[] | undefined;
  ttl: number;
}

interface ToastApi {
  success: (title: string, description?: string) => void;
  info: (title: string, description?: string) => void;
  /** Show an API error with its message, safeguard list and a copyable request id. */
  error: (err: unknown, title?: string) => void;
}

const ToastContext = createContext<ToastApi | null>(null);

export function useToast(): ToastApi {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used within <ToastProvider>");
  return ctx;
}

const icons = { success: CircleCheck, error: CircleAlert, info: Info } as const;
const toneStyle: Record<ToastTone, string> = {
  success: "text-ok-soft-ink",
  error: "text-danger-fg",
  info: "text-info-soft-ink",
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const counter = useRef(0);

  const dismiss = useCallback((id: number) => setItems((xs) => xs.filter((x) => x.id !== id)), []);

  const push = useCallback(
    (t: Omit<ToastItem, "id" | "ttl">, ttl: number) => {
      const id = ++counter.current;
      setItems((xs) => [...xs.slice(-3), { ...t, id, ttl }]);
    },
    [],
  );

  const api = useMemo<ToastApi>(
    () => ({
      success: (title, description) => push({ tone: "success", title, description }, 5000),
      info: (title, description) => push({ tone: "info", title, description }, 5000),
      error: (err, title) => {
        const e = toApiError(err);
        push(
          {
            tone: "error",
            title: title ?? e.message,
            description: title ? e.message : hintFor(e.code),
            requestId: e.requestId,
            details: e.violations.map((v) => v.message),
          },
          14000,
        );
      },
    }),
    [push],
  );

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div
        role="region"
        aria-label="Notifications"
        className="pointer-events-none fixed bottom-4 right-4 z-[90] flex w-[calc(100vw-2rem)] max-w-sm flex-col gap-2"
      >
        {items.map((t) => (
          <ToastCard key={t.id} toast={t} onDismiss={dismiss} />
        ))}
      </div>
    </ToastContext.Provider>
  );
}

/**
 * One notification. The auto-dismiss timer pauses while the pointer is over it or focus is inside it, so people who
 * read slowly, use a screen magnifier or are tabbing to the "copy request id" button never lose it mid-action (WCAG 2.2.1).
 */
function ToastCard({ toast: t, onDismiss }: { toast: ToastItem; onDismiss: (id: number) => void }) {
  const [paused, setPaused] = useState(false);
  useEffect(() => {
    if (paused) return;
    const timer = setTimeout(() => onDismiss(t.id), t.ttl);
    return () => clearTimeout(timer);
  }, [paused, t.id, t.ttl, onDismiss]);

  const Icon = icons[t.tone];
  return (
    <div
      role={t.tone === "error" ? "alert" : "status"}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setPaused(false);
      }}
      className="af-pop-in pointer-events-auto rounded-lg border border-line bg-surface p-3 shadow-lg"
    >
      <div className="flex items-start gap-3">
        <Icon aria-hidden className={cn("mt-0.5 h-4 w-4 shrink-0", toneStyle[t.tone])} />
        <div className="min-w-0 flex-1 space-y-1">
          <p className="text-sm font-medium text-ink">{t.title}</p>
          {t.description ? <p className="text-[13px] text-muted">{t.description}</p> : null}
          {t.details && t.details.length > 0 ? (
            <ul className="list-disc space-y-0.5 pl-4 text-[13px] text-muted">
              {t.details.map((d, i) => (
                <li key={i}>{d}</li>
              ))}
            </ul>
          ) : null}
          {t.requestId ? <RequestIdChip requestId={t.requestId} /> : null}
        </div>
        <button
          type="button"
          aria-label="Dismiss notification"
          onClick={() => onDismiss(t.id)}
          className="rounded p-1 text-muted hover:bg-subtle hover:text-ink"
        >
          <X aria-hidden className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}

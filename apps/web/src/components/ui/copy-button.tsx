"use client";

import { Check, Copy } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { cn } from "./cn";

/** Copies `value` to the clipboard; announces success to assistive tech. */
export function CopyButton({
  value,
  label = "Copy",
  className,
  iconOnly = true,
}: {
  value: string;
  label?: string;
  className?: string;
  iconOnly?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => void (timer.current && clearTimeout(timer.current)), []);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <button
      type="button"
      onClick={() => void copy()}
      aria-label={copied ? "Copied" : label}
      title={copied ? "Copied" : label}
      className={cn(
        "inline-flex min-h-6 min-w-6 items-center justify-center gap-1.5 rounded-md p-1 text-xs text-muted transition-colors hover:bg-subtle hover:text-ink",
        className,
      )}
    >
      {copied ? <Check aria-hidden className="h-3.5 w-3.5 text-ok-soft-ink" /> : <Copy aria-hidden className="h-3.5 w-3.5" />}
      {iconOnly ? null : <span>{copied ? "Copied" : label}</span>}
      <span role="status" aria-live="polite" className="sr-only">
        {copied ? "Copied to clipboard" : ""}
      </span>
    </button>
  );
}

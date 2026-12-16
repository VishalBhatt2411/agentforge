import type { HTMLAttributes } from "react";
import { cn } from "./cn";
import type { Tone } from "@/lib/status";

export const toneClasses: Record<Tone, string> = {
  neutral: "bg-subtle text-muted border-line",
  info: "bg-info-soft text-info-soft-ink border-transparent",
  success: "bg-ok-soft text-ok-soft-ink border-transparent",
  warning: "bg-warn-soft text-warn-soft-ink border-warn-line/50",
  danger: "bg-danger-soft text-danger-soft-ink border-transparent",
  accent: "bg-accent-soft text-accent-soft-ink border-transparent",
};

export function Badge({ tone = "neutral", className, ...rest }: HTMLAttributes<HTMLSpanElement> & { tone?: Tone }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium",
        toneClasses[tone],
        className,
      )}
      {...rest}
    />
  );
}

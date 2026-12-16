import { CircleAlert, CircleCheck, Info, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "./cn";

type AlertTone = "info" | "success" | "warning" | "danger";

const styles: Record<AlertTone, string> = {
  info: "border-info-soft-ink/20 bg-info-soft text-info-soft-ink",
  success: "border-ok-soft-ink/20 bg-ok-soft text-ok-soft-ink",
  warning: "border-warn-line/60 bg-warn-soft text-warn-soft-ink",
  danger: "border-danger/30 bg-danger-soft text-danger-soft-ink",
};

const icons = { info: Info, success: CircleCheck, warning: TriangleAlert, danger: CircleAlert } as const;

export function Alert({
  tone = "info",
  title,
  children,
  className,
  live = false,
}: {
  tone?: AlertTone;
  title?: ReactNode;
  children?: ReactNode;
  className?: string;
  /** Announce to assistive tech when it appears (errors / async results). */
  live?: boolean;
}) {
  const Icon = icons[tone];
  return (
    <div
      role={live ? (tone === "danger" ? "alert" : "status") : undefined}
      className={cn("flex gap-3 rounded-md border px-4 py-3 text-sm", styles[tone], className)}
    >
      <Icon aria-hidden className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="min-w-0 space-y-1">
        {title ? <p className="font-semibold">{title}</p> : null}
        {children ? <div className="text-[13px] leading-relaxed">{children}</div> : null}
      </div>
    </div>
  );
}

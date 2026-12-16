import { Ban, CircleAlert, CircleCheck, CircleDot, CirclePause, CircleX, Clock, Eye, LoaderCircle, Pencil, type LucideIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/components/ui/cn";
import { statusMeta, type StatusIcon } from "@/lib/status";

const ICONS: Record<StatusIcon, LucideIcon> = {
  check: CircleCheck,
  x: CircleX,
  alert: CircleAlert,
  clock: Clock,
  spinner: LoaderCircle,
  dot: CircleDot,
  ban: Ban,
  pause: CirclePause,
  pencil: Pencil,
  eye: Eye,
};

/** The single visual for every status in the product. Icon + text label: colour is never the only signal. */
export function StatusBadge({ status, label, className }: { status: string; label?: string; className?: string }) {
  const meta = statusMeta(status);
  const Icon = ICONS[meta.icon];
  return (
    <Badge tone={meta.tone} className={className} data-status={status}>
      <Icon aria-hidden className={cn("h-3 w-3", meta.icon === "spinner" && "af-spin")} />
      {label ?? meta.label}
    </Badge>
  );
}

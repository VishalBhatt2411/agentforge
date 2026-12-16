import { Factory, FlaskConical, Wrench } from "lucide-react";
import { cn } from "@/components/ui/cn";
import { envMeta } from "@/lib/status";

/**
 * Environment of a Salesforce org. Production is unmistakable (solid red + warning wording);
 * sandbox is calm, developer edition neutral. The label is always text, never colour alone.
 */
export function EnvironmentBadge({ orgType, className, size = "md" }: { orgType: string; className?: string; size?: "sm" | "md" }) {
  const meta = envMeta(orgType);
  const Icon = meta.tone === "prod" ? Factory : meta.tone === "sandbox" ? FlaskConical : Wrench;
  return (
    <span
      data-env={orgType}
      title={meta.description}
      className={cn(
        "inline-flex items-center gap-1 whitespace-nowrap rounded-md font-semibold",
        size === "sm" ? "px-1.5 py-0.5 text-[11px]" : "px-2 py-0.5 text-xs",
        meta.tone === "prod" && "bg-prod text-prod-ink uppercase tracking-wide ring-1 ring-prod",
        meta.tone === "sandbox" && "border border-info-soft-ink/25 bg-info-soft text-info-soft-ink",
        meta.tone === "dev" && "border border-line-strong bg-subtle text-muted",
        className,
      )}
    >
      <Icon aria-hidden className="h-3 w-3" />
      {meta.label}
    </span>
  );
}

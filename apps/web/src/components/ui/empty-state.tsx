import type { ReactNode } from "react";

export function EmptyState({
  icon,
  title,
  description,
  action,
  as: Heading = "h2",
}: {
  icon?: ReactNode;
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  /** Heading level. Defaults to h2 (it usually follows the page title); use "h3" only when it sits under a section h2, e.g. inside a drawer. */
  as?: "h2" | "h3";
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 px-6 py-12 text-center">
      {icon ? (
        <div aria-hidden className="flex h-12 w-12 items-center justify-center rounded-full bg-accent-soft text-accent-soft-ink">
          {icon}
        </div>
      ) : null}
      <Heading className="text-[15px] font-semibold text-ink">{title}</Heading>
      {description ? <p className="max-w-md text-[13px] text-muted">{description}</p> : null}
      {action ? <div className="mt-1">{action}</div> : null}
    </div>
  );
}

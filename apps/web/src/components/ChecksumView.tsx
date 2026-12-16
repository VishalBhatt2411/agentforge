import { CopyButton } from "@/components/ui/copy-button";
import { cn } from "@/components/ui/cn";
import { shortChecksum } from "@/lib/format";

/** Package checksum: short form for scanning, full value always available (selectable, copyable). */
export function ChecksumView({
  checksum,
  variant = "inline",
  className,
}: {
  checksum: string;
  variant?: "inline" | "block";
  className?: string;
}) {
  if (variant === "block") {
    return (
      <div className={cn("rounded-md border border-line bg-code p-3", className)}>
        <div className="flex items-start justify-between gap-2">
          <code
            data-testid="checksum-full"
            className="min-w-0 break-all font-mono text-[13px] leading-relaxed text-ink"
            aria-label={`Full package checksum ${checksum}`}
          >
            {checksum}
          </code>
          <CopyButton value={checksum} label="Copy full checksum" />
        </div>
      </div>
    );
  }
  return (
    <span className={cn("inline-flex items-center gap-1", className)}>
      <code title={checksum} className="rounded bg-code px-1.5 py-0.5 font-mono text-xs text-ink">
        {shortChecksum(checksum)}…
      </code>
      <CopyButton value={checksum} label="Copy full checksum" />
    </span>
  );
}

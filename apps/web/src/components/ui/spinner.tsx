import { LoaderCircle } from "lucide-react";
import { cn } from "./cn";

export function Spinner({ className, label }: { className?: string; label?: string }) {
  return (
    <span role={label ? "status" : undefined} aria-label={label} className="inline-flex">
      <LoaderCircle aria-hidden className={cn("af-spin h-4 w-4", className)} />
    </span>
  );
}

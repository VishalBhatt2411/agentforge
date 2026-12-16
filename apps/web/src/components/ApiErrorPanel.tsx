import { ListChecks } from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { RequestIdChip } from "@/components/RequestIdChip";
import { hintFor, toApiError } from "@/lib/api/errors";

/**
 * Renders any thrown error from the API layer: message, plain-language hint, gate-violation checklist
 * (409 GATE_VIOLATION), server-side field errors that are not shown next to a field, and a copyable request id.
 */
export function ApiErrorPanel({
  error,
  title = "Something went wrong",
  className,
  showFieldErrors = false,
}: {
  error: unknown;
  title?: string;
  className?: string;
  /** Also list 422 field errors (use when the form cannot place them next to fields). */
  showFieldErrors?: boolean;
}) {
  if (!error) return null;
  const err = toApiError(error);
  const hint = hintFor(err.code);
  return (
    <Alert tone="danger" title={title} live className={className}>
      <p>{err.message}</p>
      {hint ? <p className="mt-1">{hint}</p> : null}
      {err.violations.length > 0 ? (
        <div className="mt-2">
          <p className="flex items-center gap-1.5 font-medium">
            <ListChecks aria-hidden className="h-3.5 w-3.5" /> Blocked by {err.violations.length === 1 ? "this safeguard" : "these safeguards"}
          </p>
          <ul className="mt-1 list-disc space-y-1 pl-5" aria-label="Safeguard violations">
            {err.violations.map((v) => (
              <li key={`${v.code}:${v.message}`}>
                <span>{v.message}</span> <code className="rounded bg-black/10 px-1 font-mono text-[11px]">{v.code}</code>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {showFieldErrors && err.fieldErrors.length > 0 ? (
        <ul className="mt-2 list-disc space-y-1 pl-5">
          {err.fieldErrors.map((f, i) => (
            <li key={i}>
              {f.loc.length > 0 ? <code className="font-mono text-[11px]">{f.loc.join(".")}</code> : null} {f.message}
            </li>
          ))}
        </ul>
      ) : null}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <code className="rounded bg-black/10 px-1.5 py-0.5 font-mono text-[11px]">{err.code}</code>
        <RequestIdChip requestId={err.requestId} />
      </div>
    </Alert>
  );
}

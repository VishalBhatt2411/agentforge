"use client";

import * as RDialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useRef, type ReactNode } from "react";
import { cn } from "@/components/ui/cn";

const sizes = { sm: "max-w-md", md: "max-w-xl", lg: "max-w-3xl", xl: "max-w-5xl" } as const;

/**
 * Accessible modal (Radix): focus trap, Esc to close, focus returns to the trigger, scroll lock, labelled by its title.
 */
export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  size = "md",
  dismissible = true,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  size?: keyof typeof sizes;
  /** When false, outside-click and Esc do not close (use while a destructive request is in flight). */
  dismissible?: boolean;
}) {
  const bodyRef = useRef<HTMLDivElement>(null);
  const footerRef = useRef<HTMLDivElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);

  /**
   * Initial focus (WCAG 2.4.3): the first form control in the body, else the first footer button (Cancel comes first in
   * confirm dialogs, so a destructive action is never the default). Radix would otherwise focus the header's close button.
   */
  function focusFirstUseful(e: Event) {
    // This dialog is controlled (no Radix Trigger), so Radix cannot restore focus itself: remember the opener here.
    openerRef.current = document.activeElement instanceof HTMLElement && document.activeElement !== document.body ? document.activeElement : null;
    const target =
      bodyRef.current?.querySelector<HTMLElement>("input:not([type=hidden]):not(:disabled), textarea:not(:disabled), select:not(:disabled)") ??
      footerRef.current?.querySelector<HTMLElement>("button:not(:disabled)");
    if (target) {
      e.preventDefault();
      target.focus();
    }
  }

  /** Return focus to whatever opened the dialog; if that element is gone (e.g. a closed menu item), land on <main>. */
  function restoreFocus(e: Event) {
    e.preventDefault();
    const opener = openerRef.current;
    openerRef.current = null;
    (opener?.isConnected ? opener : document.getElementById("main"))?.focus();
  }

  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <RDialog.Portal>
        <RDialog.Overlay className="af-fade-in fixed inset-0 z-50 bg-black/50 backdrop-blur-[1px]" />
        <RDialog.Content
          {...(description ? {} : { "aria-describedby": undefined })}
          onOpenAutoFocus={focusFirstUseful}
          onCloseAutoFocus={restoreFocus}
          onInteractOutside={(e) => {
            if (!dismissible) e.preventDefault();
          }}
          onEscapeKeyDown={(e) => {
            if (!dismissible) e.preventDefault();
          }}
          className={cn(
            "af-pop-in fixed left-1/2 top-1/2 z-50 flex max-h-[90dvh] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 flex-col rounded-xl border border-line bg-surface shadow-lg",
            sizes[size],
          )}
        >
          <div className="flex items-start justify-between gap-4 border-b border-line px-6 py-4">
            <div className="min-w-0">
              <RDialog.Title className="text-base font-semibold text-ink">{title}</RDialog.Title>
              {description ? (
                <RDialog.Description className="mt-1 text-[13px] text-muted">{description}</RDialog.Description>
              ) : null}
            </div>
            <RDialog.Close
              aria-label="Close dialog"
              className="rounded-md p-1.5 text-muted hover:bg-subtle hover:text-ink"
            >
              <X aria-hidden className="h-4 w-4" />
            </RDialog.Close>
          </div>
          <div ref={bodyRef} className="min-h-0 flex-1 space-y-4 overflow-y-auto px-6 py-5">
            {children}
          </div>
          {footer ? (
            <div ref={footerRef} className="flex flex-wrap items-center justify-end gap-2 border-t border-line bg-subtle/40 px-6 py-3">
              {footer}
            </div>
          ) : null}
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

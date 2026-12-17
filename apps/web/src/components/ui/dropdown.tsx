"use client";

import * as RMenu from "@radix-ui/react-dropdown-menu";
import type { ComponentProps } from "react";
import { cn } from "./cn";

export const Menu = RMenu.Root;
export const MenuTrigger = RMenu.Trigger;

export function MenuContent({ className, sideOffset = 6, ...rest }: ComponentProps<typeof RMenu.Content>) {
  return (
    <RMenu.Portal>
      <RMenu.Content
        sideOffset={sideOffset}
        className={cn("af-pop-in z-[70] min-w-52 rounded-lg border border-line bg-surface p-1 shadow-lg", className)}
        {...rest}
      />
    </RMenu.Portal>
  );
}

export function MenuItem({ className, ...rest }: ComponentProps<typeof RMenu.Item>) {
  return (
    <RMenu.Item
      className={cn(
        "flex cursor-pointer select-none items-center gap-2 rounded-md px-3 py-2 text-sm text-ink outline-none data-[disabled]:cursor-not-allowed data-[disabled]:opacity-50 data-[highlighted]:bg-subtle data-[highlighted]:ring-2 data-[highlighted]:ring-inset data-[highlighted]:ring-accent-fg",
        className,
      )}
      {...rest}
    />
  );
}

export function MenuLabel({ className, ...rest }: ComponentProps<typeof RMenu.Label>) {
  return <RMenu.Label className={cn("px-3 py-1.5 text-xs font-medium uppercase tracking-wide text-faint", className)} {...rest} />;
}

export function MenuSeparator() {
  return <RMenu.Separator className="my-1 h-px bg-line" />;
}

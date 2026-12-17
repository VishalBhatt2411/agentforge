import type { ElementType, ReactNode } from "react";

/**
 * A scrollable area that keyboard users can reach and scroll (WCAG 2.1.1). Overflowing content with no focusable
 * child is otherwise unreachable without a mouse. Always give it a `label` so screen readers announce what it holds.
 */
export function ScrollRegion({
  label,
  as: Tag = "div",
  className,
  children,
}: {
  label: string;
  as?: ElementType;
  className?: string;
  children: ReactNode;
}) {
  return (
    // `relative` makes this the containing block for absolutely positioned `sr-only` text inside it (e.g. the copy button's
    // live region); otherwise that text is positioned against the page and widens the document on phones.
    <Tag role="region" aria-label={label} tabIndex={0} className={className ? `relative ${className}` : "relative"}>
      {children}
    </Tag>
  );
}

"use client";

import { useEffect } from "react";

const appName = process.env["NEXT_PUBLIC_APP_NAME"] ?? "AgentForge";

/**
 * Sets the tab title to the entity being viewed ("Sales assistant agent · AgentForge"). The route-level metadata can only say
 * "Project"; the specific name is what screen-reader users hear on navigation and what tells browser tabs apart (WCAG 2.4.2).
 */
export function useDocumentTitle(title: string | undefined): void {
  useEffect(() => {
    if (!title) return;
    const previous = document.title;
    document.title = `${title} · ${appName}`;
    return () => {
      document.title = previous;
    };
  }, [title]);
}

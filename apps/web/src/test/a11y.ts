import axe from "axe-core";
import { expect } from "vitest";

/**
 * Runs axe-core (WCAG 2.0/2.1/2.2 A + AA and best-practice rules) on a rendered fragment and fails with a readable list.
 * Colour contrast is skipped (jsdom has no layout/colour engine — it is covered by the browser audit and the design
 * tokens), as are page-level rules that cannot hold for an isolated component (landmarks, page title, h1).
 */
export async function expectNoA11yViolations(root: Element): Promise<void> {
  // axe probes canvas for icon-ligature detection; jsdom has no canvas and would log "Not implemented".
  HTMLCanvasElement.prototype.getContext = (() => null) as typeof HTMLCanvasElement.prototype.getContext;
  const result = await axe.run(root, {
    runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"] },
    rules: {
      "color-contrast": { enabled: false },
      region: { enabled: false },
      "page-has-heading-one": { enabled: false },
      "landmark-one-main": { enabled: false },
      "document-title": { enabled: false },
      "html-has-lang": { enabled: false },
    },
  });
  const summary = result.violations.map((v) => `${v.id} (${v.impact}): ${v.help}\n  ${v.nodes.map((n) => n.html.slice(0, 140)).join("\n  ")}`);
  expect(summary, summary.join("\n")).toEqual([]);
}

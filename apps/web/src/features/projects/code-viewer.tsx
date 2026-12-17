"use client";

import { useMemo, type ReactNode } from "react";

type Rule = readonly [cls: string, source: string];

const TOKEN_CLASS: Record<string, string> = {
  comment: "text-faint italic",
  string: "text-ok-soft-ink",
  tag: "text-accent-soft-ink font-medium",
  attr: "text-info-soft-ink",
  key: "text-accent-soft-ink",
  number: "text-warn-soft-ink",
  keyword: "text-danger-soft-ink font-medium",
};

const XML_RULES: Rule[] = [
  ["comment", String.raw`<!--[\s\S]*?-->`],
  ["string", String.raw`"[^"\n]*"|'[^'\n]*'`],
  ["tag", String.raw`<\?xml|\?>|<\/?[A-Za-z_][\w:.-]*|\/?>`],
  ["attr", String.raw`[\w:.-]+(?==)`],
];
const YAML_RULES: Rule[] = [
  ["comment", String.raw`#[^\n]*`],
  ["string", String.raw`"(?:[^"\\\n]|\\.)*"|'[^'\n]*'`],
  ["key", String.raw`^[ \t-]*[\w."/-]+(?=:)`],
  ["keyword", String.raw`\b(?:true|false|null)\b`],
  ["number", String.raw`\b\d+(?:\.\d+)?\b`],
];
const JSON_RULES: Rule[] = [
  ["key", String.raw`"(?:[^"\\\n]|\\.)*"(?=\s*:)`],
  ["string", String.raw`"(?:[^"\\\n]|\\.)*"`],
  ["keyword", String.raw`\b(?:true|false|null)\b`],
  ["number", String.raw`-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b`],
];
const GENERIC_RULES: Rule[] = [
  ["comment", String.raw`#[^\n]*|\/\/[^\n]*`],
  ["string", String.raw`"(?:[^"\\\n]|\\.)*"|'[^'\n]*'`],
  ["number", String.raw`\b\d+(?:\.\d+)?\b`],
];

export function languageFor(path: string): "xml" | "yaml" | "json" | "text" {
  const p = path.toLowerCase();
  if (p.endsWith(".xml") || p.endsWith("-meta.xml")) return "xml";
  if (p.endsWith(".yaml") || p.endsWith(".yml")) return "yaml";
  if (p.endsWith(".json")) return "json";
  return "text";
}

function rulesFor(lang: ReturnType<typeof languageFor>): Rule[] {
  return lang === "xml" ? XML_RULES : lang === "yaml" ? YAML_RULES : lang === "json" ? JSON_RULES : GENERIC_RULES;
}

/** Tiny dependency-free tokenizer → React nodes (never innerHTML; file content is untrusted). */
export function highlight(text: string, lang: ReturnType<typeof languageFor>): ReactNode[] {
  const rules = rulesFor(lang);
  const re = new RegExp(rules.map(([, src], i) => `(?<t${i}>${src})`).join("|"), "gm");
  const out: ReactNode[] = [];
  let last = 0;
  let n = 0;
  for (const m of text.matchAll(re)) {
    const start = m.index ?? 0;
    if (m[0].length === 0) continue;
    if (start > last) out.push(text.slice(last, start));
    const idx = rules.findIndex((_, i) => m.groups?.[`t${i}`] !== undefined);
    const cls = idx >= 0 ? TOKEN_CLASS[rules[idx]?.[0] ?? ""] : undefined;
    out.push(
      <span key={n++} className={cls}>
        {m[0]}
      </span>,
    );
    last = start + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const MAX_CHARS = 200_000;

export default function CodeViewer({ path, content }: { path: string; content: string }) {
  const truncated = content.length > MAX_CHARS;
  const shown = truncated ? content.slice(0, MAX_CHARS) : content;
  const lines = useMemo(() => shown.split("\n").length, [shown]);
  const nodes = useMemo(() => highlight(shown, languageFor(path)), [shown, path]);
  return (
    <div className="overflow-hidden rounded-md border border-line bg-code">
      <div className="flex max-h-[32rem] overflow-auto font-mono text-xs leading-5">
        <div aria-hidden className="select-none border-r border-line bg-subtle/60 px-3 py-3 text-right text-faint">
          {Array.from({ length: lines }, (_, i) => (
            <div key={i}>{i + 1}</div>
          ))}
        </div>
        {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- scrollable code must be keyboard focusable (WCAG 2.1.1) */}
        <pre tabIndex={0} aria-label={`Contents of ${path}`} className="min-w-0 flex-1 px-4 py-3 text-ink">
          <code>{nodes}</code>
        </pre>
      </div>
      {truncated ? <p className="border-t border-line px-4 py-2 text-xs text-warn-soft-ink">Showing the first {MAX_CHARS.toLocaleString()} characters. Download the ZIP for the full file.</p> : null}
    </div>
  );
}

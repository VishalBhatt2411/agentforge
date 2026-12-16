/**
 * Runtime narrowing helpers for the loosely-typed JSON blobs the API returns as `{ [key: string]: unknown }`
 * (specs, analyses, run results, snapshots). They never throw and never cast.
 */
export type JsonRecord = Record<string, unknown>;

export function isRecord(v: unknown): v is JsonRecord {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

export function asRecord(v: unknown): JsonRecord {
  return isRecord(v) ? v : {};
}

export function asArray(v: unknown): unknown[] {
  return Array.isArray(v) ? v : [];
}

export function asString(v: unknown): string | undefined {
  return typeof v === "string" ? v : undefined;
}

export function asNumber(v: unknown): number | undefined {
  return typeof v === "number" && Number.isFinite(v) ? v : undefined;
}

export function asBoolean(v: unknown): boolean | undefined {
  return typeof v === "boolean" ? v : undefined;
}

export function asStringArray(v: unknown): string[] {
  return asArray(v).filter((x): x is string => typeof x === "string");
}

export function asRecordArray(v: unknown): JsonRecord[] {
  return asArray(v).filter(isRecord);
}

/** First string value found among candidate keys. */
export function pickString(r: JsonRecord, ...keys: string[]): string | undefined {
  for (const k of keys) {
    const s = asString(r[k]);
    if (s) return s;
  }
  return undefined;
}

/** Human-readable one-liner for an arbitrary JSON value (used for untrusted/unknown shapes). */
export function previewValue(v: unknown, max = 120): string {
  let s: string;
  if (typeof v === "string") s = v;
  else if (v === null || v === undefined) s = "—";
  else if (typeof v === "number" || typeof v === "boolean") s = String(v);
  else s = JSON.stringify(v) ?? "";
  return s.length > max ? `${s.slice(0, max - 1)}…` : s;
}

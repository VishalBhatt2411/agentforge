import { z } from "zod";

/**
 * UI mirror of the canonical AgentSpec (apps/api domain/spec.py, schema 1.0). Used for typed editing and instant
 * feedback only — the API re-validates everything and its 422 field errors are authoritative.
 */
export const KEY_PATTERN = /^[a-z][a-z0-9_]{0,62}$/;
const API_NAME_PATTERN = /^[A-Za-z](?:[A-Za-z0-9]|_(?!_))*[A-Za-z0-9]$|^[A-Za-z]$/;

const inputSchema = z.object({
  name: z.string().default(""),
  type: z.enum(["string", "id", "date", "boolean", "number"]).default("string"),
  description: z.string().default(""),
  required: z.boolean().default(true),
});

const dataReqSchema = z.object({
  object: z.string().default(""),
  fields: z.array(z.string()).default([]),
  access: z.enum(["read", "create", "update"]).default("read"),
  provenance: z.enum(["verified", "assumed"]).default("assumed"),
});

const componentSchema = z.object({
  key: z.string().default(""),
  kind: z.literal("agent_component").default("agent_component"),
  label: z.string().default(""),
  purpose: z.string().default(""),
  instructions: z.array(z.string()).default([]),
  data_requirements: z.array(dataReqSchema).default([]),
  actions: z.array(z.string()).default([]),
});

const actionSchema = z.object({
  key: z.string().default(""),
  label: z.string().default(""),
  description: z.string().default(""),
  implementation: z.enum(["standard", "flow", "apex"]).default("standard"),
  inputs: z.array(inputSchema).default([]),
  outputs: z.array(inputSchema).default([]),
  requires_confirmation: z.boolean().default(false),
  mutates_data: z.boolean().default(false),
  authorization: z.literal("respect_running_user_access").default("respect_running_user_access"),
  rationale: z.string().nullable().default(null),
  reuse_existing: z.string().nullable().default(null),
});

export const specSchema = z.object({
  schema_version: z.string().default("1.0"),
  agent: z.object({
    developer_name: z.string().default(""),
    label: z.string().default(""),
    purpose: z.string().default(""),
    agent_family: z.string().default("internal"),
    target_api_version: z.string().default(""),
  }),
  components: z.array(componentSchema).default([]),
  actions: z.array(actionSchema).default([]),
  guardrails: z.array(z.string()).default([]),
  assumptions: z.array(z.object({ statement: z.string().default(""), area: z.string().default("metadata") })).default([]),
  unresolved_questions: z.array(z.object({ question: z.string().default(""), blocking: z.boolean().default(false) })).default([]),
});

export type SpecDraft = z.infer<typeof specSchema>;
export type SpecComponent = SpecDraft["components"][number];
export type SpecAction = SpecDraft["actions"][number];
export type SpecInput = SpecAction["inputs"][number];
export type DataRequirement = SpecComponent["data_requirements"][number];

export type ParsedSpec = { ok: true; spec: SpecDraft } | { ok: false; error: string };

export function parseSpec(raw: unknown): ParsedSpec {
  const r = specSchema.safeParse(raw);
  if (r.success) return { ok: true, spec: r.data };
  return { ok: false, error: r.error.issues[0] ? `${r.error.issues[0].path.join(".")}: ${r.error.issues[0].message}` : "Unrecognised spec shape." };
}

export const newComponent = (): SpecComponent => ({ key: "", kind: "agent_component", label: "", purpose: "", instructions: [""], data_requirements: [], actions: [] });
export const newAction = (): SpecAction => ({
  key: "",
  label: "",
  description: "",
  implementation: "standard",
  inputs: [],
  outputs: [],
  requires_confirmation: false,
  mutates_data: false,
  authorization: "respect_running_user_access",
  rationale: null,
  reuse_existing: null,
});
export const newInput = (): SpecInput => ({ name: "", type: "string", description: "", required: true });
export const newDataRequirement = (): DataRequirement => ({ object: "", fields: [], access: "read", provenance: "assumed" });

const blank = (s: string) => s.trim().length === 0;

/** Client-side mirror of the structural rules, keyed by dotted path ("components.0.key"). */
export function validateSpec(s: SpecDraft): Record<string, string> {
  const e: Record<string, string> = {};
  const a = s.agent;
  if (blank(a.developer_name)) e["agent.developer_name"] = "Required.";
  else if (!API_NAME_PATTERN.test(a.developer_name) || a.developer_name.length > 80) e["agent.developer_name"] = "Use a Salesforce API name: letters, digits, single underscores; start with a letter.";
  if (blank(a.label)) e["agent.label"] = "Required.";
  if (blank(a.purpose)) e["agent.purpose"] = "Required.";
  if (!/^\d{2}\.0$/.test(a.target_api_version)) e["agent.target_api_version"] = "Use the form 66.0.";

  if (s.components.length === 0) e["components"] = "At least one component is required.";
  const ckeys = new Set<string>();
  const akeys = new Set(s.actions.map((x) => x.key));
  s.components.forEach((c, i) => {
    const p = `components.${i}`;
    if (!KEY_PATTERN.test(c.key)) e[`${p}.key`] = "Lower-case letters, digits and underscores; start with a letter.";
    else if (ckeys.has(c.key)) e[`${p}.key`] = "Duplicate component key.";
    ckeys.add(c.key);
    if (blank(c.label)) e[`${p}.label`] = "Required.";
    if (blank(c.purpose)) e[`${p}.purpose`] = "Required.";
    if (c.instructions.length === 0) e[`${p}.instructions`] = "At least one instruction is required.";
    c.instructions.forEach((t, j) => {
      if (blank(t)) e[`${p}.instructions.${j}`] = "Empty instruction.";
    });
    c.data_requirements.forEach((d, j) => {
      if (blank(d.object)) e[`${p}.data_requirements.${j}.object`] = "Required.";
    });
    const missing = c.actions.filter((k) => !akeys.has(k));
    if (missing.length) e[`${p}.actions`] = `Unknown actions: ${missing.join(", ")}.`;
  });

  const seen = new Set<string>();
  s.actions.forEach((x, i) => {
    const p = `actions.${i}`;
    if (!KEY_PATTERN.test(x.key)) e[`${p}.key`] = "Lower-case letters, digits and underscores; start with a letter.";
    else if (seen.has(x.key)) e[`${p}.key`] = "Duplicate action key.";
    seen.add(x.key);
    if (blank(x.label)) e[`${p}.label`] = "Required.";
    if (blank(x.description)) e[`${p}.description`] = "Required.";
    if (x.mutates_data && !x.requires_confirmation) e[`${p}.requires_confirmation`] = "An action that changes data must require confirmation.";
    [...x.inputs.map((v, j) => [`${p}.inputs.${j}`, v] as const), ...x.outputs.map((v, j) => [`${p}.outputs.${j}`, v] as const)].forEach(([pp, v]) => {
      if (!KEY_PATTERN.test(v.name)) e[`${pp}.name`] = "Lower-case snake_case name.";
      if (blank(v.description)) e[`${pp}.description`] = "Required.";
    });
  });

  if (s.guardrails.length === 0) e["guardrails"] = "At least one guardrail is required.";
  s.guardrails.forEach((g, i) => {
    if (blank(g)) e[`guardrails.${i}`] = "Empty guardrail.";
  });
  s.assumptions.forEach((x, i) => {
    if (blank(x.statement)) e[`assumptions.${i}.statement`] = "Required.";
  });
  s.unresolved_questions.forEach((x, i) => {
    if (blank(x.question)) e[`unresolved_questions.${i}.question`] = "Required.";
  });
  return e;
}

export interface SpecDiff {
  agent: { field: string; from: string; to: string }[];
  components: { added: string[]; removed: string[]; changed: string[] };
  actions: { added: string[]; removed: string[]; changed: string[] };
  guardrails: { added: string[]; removed: string[] };
  empty: boolean;
}

function diffByKey<T extends { key: string }>(from: T[], to: T[]) {
  const a = new Map(from.map((x) => [x.key, x] as const));
  const b = new Map(to.map((x) => [x.key, x] as const));
  return {
    added: [...b.keys()].filter((k) => !a.has(k)),
    removed: [...a.keys()].filter((k) => !b.has(k)),
    changed: [...b.keys()].filter((k) => a.has(k) && JSON.stringify(a.get(k)) !== JSON.stringify(b.get(k))),
  };
}

/** Cheap structural summary of what changed between two revisions (from → to). */
export function diffSpecs(from: SpecDraft, to: SpecDraft): SpecDiff {
  const agent = (["developer_name", "label", "purpose", "target_api_version"] as const)
    .filter((k) => from.agent[k] !== to.agent[k])
    .map((k) => ({ field: k, from: from.agent[k], to: to.agent[k] }));
  const components = diffByKey(from.components, to.components);
  const actions = diffByKey(from.actions, to.actions);
  const guardrails = {
    added: to.guardrails.filter((g) => !from.guardrails.includes(g)),
    removed: from.guardrails.filter((g) => !to.guardrails.includes(g)),
  };
  const empty =
    agent.length === 0 &&
    [components, actions].every((d) => d.added.length + d.removed.length + d.changed.length === 0) &&
    guardrails.added.length + guardrails.removed.length === 0;
  return { agent, components, actions, guardrails, empty };
}

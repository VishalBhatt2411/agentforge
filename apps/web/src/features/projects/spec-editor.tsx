"use client";

import { Plus, Trash2 } from "lucide-react";
import { createContext, useContext, type ReactNode } from "react";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/form";
import {
  newAction,
  newComponent,
  newDataRequirement,
  newInput,
  type DataRequirement,
  type SpecAction,
  type SpecComponent,
  type SpecDraft,
  type SpecInput,
} from "./spec-model";

type Errors = Record<string, string>;

function Text({
  label,
  value,
  onChange,
  error,
  hint,
  multiline,
  mono,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  error: string | undefined;
  hint?: string;
  multiline?: boolean;
  mono?: boolean;
}) {
  return (
    <Field label={label} error={error} {...(hint ? { hint } : {})}>
      {(p) =>
        multiline ? (
          <Textarea {...p} rows={3} value={value} onChange={(e) => onChange(e.target.value)} />
        ) : (
          <Input {...p} className={mono ? "font-mono" : undefined} value={value} onChange={(e) => onChange(e.target.value)} />
        )
      }
    </Field>
  );
}

function RemoveButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <Button size="sm" variant="ghost" aria-label={label} title={label} onClick={onClick} icon={<Trash2 aria-hidden className="h-3.5 w-3.5" />}>
      <span className="sr-only">{label}</span>
    </Button>
  );
}

/**
 * Names the component/action a nested list belongs to ("action 2"), so repeated groups such as every action's
 * "Inputs" list or every "Remove input 1" button are distinguishable to screen-reader users.
 */
const OwnerContext = createContext("");
const withOwner = (text: string, owner: string, joiner = "of") => (owner ? `${text} ${joiner} ${owner}` : text);

function StringList({
  legend,
  items,
  onChange,
  errors,
  path,
  addLabel,
  itemLabel,
  rows = 2,
}: {
  legend: string;
  items: string[];
  onChange: (v: string[]) => void;
  errors: Errors;
  path: string;
  addLabel: string;
  itemLabel: string;
  rows?: number;
}) {
  const owner = useContext(OwnerContext);
  return (
    <fieldset aria-label={withOwner(legend, owner)} className="space-y-2">
      <legend className="text-[13px] font-medium">{legend}</legend>
      {errors[path] ? (
        <p role="alert" className="text-xs font-medium text-danger-fg">
          {errors[path]}
        </p>
      ) : null}
      {items.map((t, i) => (
        <div key={i} className="flex items-start gap-2">
          <div className="flex-1">
            <Field label={`${itemLabel} ${i + 1}`} error={errors[`${path}.${i}`]}>
              {(p) => <Textarea {...p} rows={rows} value={t} onChange={(e) => onChange(items.map((x, j) => (j === i ? e.target.value : x)))} />}
            </Field>
          </div>
          <div className="pt-6">
            <RemoveButton label={withOwner(`Remove ${itemLabel.toLowerCase()} ${i + 1}`, owner)} onClick={() => onChange(items.filter((_, j) => j !== i))} />
          </div>
        </div>
      ))}
      <Button size="sm" aria-label={withOwner(addLabel, owner, "to")} icon={<Plus aria-hidden className="h-3.5 w-3.5" />} onClick={() => onChange([...items, ""])}>
        {addLabel}
      </Button>
    </fieldset>
  );
}

function InputsEditor({ legend, items, onChange, errors, path }: { legend: string; items: SpecInput[]; onChange: (v: SpecInput[]) => void; errors: Errors; path: string }) {
  const owner = useContext(OwnerContext);
  const set = (i: number, patch: Partial<SpecInput>) => onChange(items.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  return (
    <fieldset aria-label={withOwner(legend, owner)} className="space-y-2">
      <legend className="text-[13px] font-medium">{legend}</legend>
      {items.map((it, i) => (
        <div key={i} className="grid gap-3 rounded-md border border-line p-3 xl:grid-cols-[1fr_9rem_2fr_auto_auto] xl:items-start">
          <Text label="Name" mono value={it.name} onChange={(v) => set(i, { name: v })} error={errors[`${path}.${i}.name`]} />
          <Field label="Type">
            {(p) => (
              <Select {...p} value={it.type} onChange={(e) => set(i, { type: e.target.value as SpecInput["type"] })}>
                {["string", "id", "date", "boolean", "number"].map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </Select>
            )}
          </Field>
          <Text label="Description" value={it.description} onChange={(v) => set(i, { description: v })} error={errors[`${path}.${i}.description`]} />
          <div className="pt-6">
            <Checkbox label="Required" checked={it.required} onChange={(e) => set(i, { required: e.target.checked })} />
          </div>
          <div className="pt-5">
            <RemoveButton label={withOwner(`Remove ${legend.toLowerCase().replace(/s$/, "")} ${i + 1}`, owner)} onClick={() => onChange(items.filter((_, j) => j !== i))} />
          </div>
        </div>
      ))}
      <Button size="sm" aria-label={withOwner(`Add ${legend.toLowerCase().replace(/s$/, "")}`, owner, "to")} icon={<Plus aria-hidden className="h-3.5 w-3.5" />} onClick={() => onChange([...items, newInput()])}>
        Add {legend.toLowerCase().replace(/s$/, "")}
      </Button>
    </fieldset>
  );
}

function DataReqEditor({ items, onChange, errors, path }: { items: DataRequirement[]; onChange: (v: DataRequirement[]) => void; errors: Errors; path: string }) {
  const owner = useContext(OwnerContext);
  const set = (i: number, patch: Partial<DataRequirement>) => onChange(items.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  return (
    <fieldset aria-label={withOwner("Data requirements", owner)} className="space-y-2">
      <legend className="text-[13px] font-medium">Data requirements</legend>
      {items.map((d, i) => (
        <div key={i} className="grid gap-3 rounded-md border border-line p-3 xl:grid-cols-[1fr_2fr_8rem_8rem_auto] xl:items-start">
          <Text label="Object" mono value={d.object} onChange={(v) => set(i, { object: v })} error={errors[`${path}.${i}.object`]} />
          <Text label="Fields (comma separated)" mono value={d.fields.join(", ")} onChange={(v) => set(i, { fields: v.split(",").map((x) => x.trim()).filter(Boolean) })} error={errors[`${path}.${i}.fields`]} />
          <Field label="Access">
            {(p) => (
              <Select {...p} value={d.access} onChange={(e) => set(i, { access: e.target.value as DataRequirement["access"] })}>
                <option>read</option>
                <option>create</option>
                <option>update</option>
              </Select>
            )}
          </Field>
          <Field label="Provenance" hint="verified = seen in the org snapshot">
            {(p) => (
              <Select {...p} value={d.provenance} onChange={(e) => set(i, { provenance: e.target.value as DataRequirement["provenance"] })}>
                <option>assumed</option>
                <option>verified</option>
              </Select>
            )}
          </Field>
          <div className="pt-6">
            <RemoveButton label={withOwner(`Remove data requirement ${i + 1}`, owner)} onClick={() => onChange(items.filter((_, j) => j !== i))} />
          </div>
        </div>
      ))}
      <Button size="sm" aria-label={withOwner("Add data requirement", owner, "to")} icon={<Plus aria-hidden className="h-3.5 w-3.5" />} onClick={() => onChange([...items, newDataRequirement()])}>
        Add data requirement
      </Button>
    </fieldset>
  );
}

function ComponentEditor({ c, index, actionKeys, onChange, onRemove, errors }: { c: SpecComponent; index: number; actionKeys: string[]; onChange: (c: SpecComponent) => void; onRemove: () => void; errors: Errors }) {
  const p = `components.${index}`;
  return (
    <Card>
      <CardHeader as="h4" title={`Topic / component ${index + 1}${c.label ? `: ${c.label}` : ""}`} actions={<RemoveButton label={`Remove component ${index + 1}`} onClick={onRemove} />} />
      <OwnerContext.Provider value={`component ${index + 1}`}>
        <CardBody className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Text label="Key" mono hint="Stable identifier, e.g. opportunity_summary" value={c.key} onChange={(v) => onChange({ ...c, key: v })} error={errors[`${p}.key`]} />
            <Text label="Label" value={c.label} onChange={(v) => onChange({ ...c, label: v })} error={errors[`${p}.label`]} />
          </div>
          <Text label="Purpose" multiline value={c.purpose} onChange={(v) => onChange({ ...c, purpose: v })} error={errors[`${p}.purpose`]} />
          <StringList legend="Instructions" itemLabel="Instruction" addLabel="Add instruction" items={c.instructions} onChange={(v) => onChange({ ...c, instructions: v })} errors={errors} path={`${p}.instructions`} />
          <DataReqEditor items={c.data_requirements} onChange={(v) => onChange({ ...c, data_requirements: v })} errors={errors} path={`${p}.data_requirements`} />
          <fieldset>
            <legend className="mb-1 text-[13px] font-medium">Actions this component may use</legend>
            {actionKeys.length === 0 ? <p className="text-[13px] text-muted">Define actions below first.</p> : null}
            <div className="flex flex-wrap gap-x-5 gap-y-1">
              {actionKeys.filter(Boolean).map((k) => (
                <Checkbox
                  key={k}
                  label={<code className="font-mono text-xs">{k}</code>}
                  checked={c.actions.includes(k)}
                  onChange={(e) => onChange({ ...c, actions: e.target.checked ? [...c.actions, k] : c.actions.filter((x) => x !== k) })}
                />
              ))}
            </div>
            {errors[`${p}.actions`] ? (
              <p role="alert" className="mt-1 text-xs font-medium text-danger-fg">
                {errors[`${p}.actions`]}
              </p>
            ) : null}
          </fieldset>
        </CardBody>
      </OwnerContext.Provider>
    </Card>
  );
}

function ActionEditor({ a, index, onChange, onRemove, errors }: { a: SpecAction; index: number; onChange: (a: SpecAction) => void; onRemove: () => void; errors: Errors }) {
  const p = `actions.${index}`;
  return (
    <Card>
      <CardHeader as="h4" title={`Action ${index + 1}${a.label ? `: ${a.label}` : ""}`} actions={<RemoveButton label={`Remove action ${index + 1}`} onClick={onRemove} />} />
      <OwnerContext.Provider value={`action ${index + 1}`}>
        <CardBody className="space-y-4">
          <div className="grid gap-4 md:grid-cols-3">
            <Text label="Key" mono value={a.key} onChange={(v) => onChange({ ...a, key: v })} error={errors[`${p}.key`]} />
            <Text label="Label" value={a.label} onChange={(v) => onChange({ ...a, label: v })} error={errors[`${p}.label`]} />
            <Field label="Implementation" hint="Prefer standard actions or Flow; Apex only when justified.">
              {(f) => (
                <Select {...f} value={a.implementation} onChange={(e) => onChange({ ...a, implementation: e.target.value as SpecAction["implementation"] })}>
                  <option value="standard">standard</option>
                  <option value="flow">flow</option>
                  <option value="apex">apex</option>
                </Select>
              )}
            </Field>
          </div>
          <Text label="Description" multiline value={a.description} onChange={(v) => onChange({ ...a, description: v })} error={errors[`${p}.description`]} />
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            <Checkbox label="Changes data" checked={a.mutates_data} onChange={(e) => onChange({ ...a, mutates_data: e.target.checked, ...(e.target.checked ? { requires_confirmation: true } : {}) })} />
            <Checkbox label="Requires user confirmation" checked={a.requires_confirmation} onChange={(e) => onChange({ ...a, requires_confirmation: e.target.checked })} />
          </div>
          {errors[`${p}.requires_confirmation`] ? (
            <Alert tone="danger" live>
              {errors[`${p}.requires_confirmation`]}
            </Alert>
          ) : null}
          <div className="grid gap-4 sm:grid-cols-2">
            <Text label="Rationale" value={a.rationale ?? ""} onChange={(v) => onChange({ ...a, rationale: v || null })} error={errors[`${p}.rationale`]} />
            <Text label="Reuse existing (Flow / invocable action API name)" mono value={a.reuse_existing ?? ""} onChange={(v) => onChange({ ...a, reuse_existing: v || null })} error={errors[`${p}.reuse_existing`]} />
          </div>
          <InputsEditor legend="Inputs" items={a.inputs} onChange={(v) => onChange({ ...a, inputs: v })} errors={errors} path={`${p}.inputs`} />
          <InputsEditor legend="Outputs" items={a.outputs} onChange={(v) => onChange({ ...a, outputs: v })} errors={errors} path={`${p}.outputs`} />
        </CardBody>
      </OwnerContext.Provider>
    </Card>
  );
}

function Section({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <section className="space-y-3">
      <div>
        <h3 className="text-[15px] font-semibold">{title}</h3>
        {description ? <p className="text-[13px] text-muted">{description}</p> : null}
      </div>
      {children}
    </section>
  );
}

/** Structured editor for the canonical agent spec. Wrap in `<fieldset disabled>` for read-only (approved) specs. */
export function SpecEditor({ draft, onChange, errors }: { draft: SpecDraft; onChange: (s: SpecDraft) => void; errors: Errors }) {
  const actionKeys = draft.actions.map((a) => a.key);
  return (
    <div className="space-y-8">
      <Section title="Agent" description="Identity of the agent. The target API version is fixed by the project's org.">
        <Card>
          <CardBody className="space-y-4">
            <div className="grid gap-4 md:grid-cols-3">
              <Text label="Developer name" mono hint="Salesforce API name" value={draft.agent.developer_name} onChange={(v) => onChange({ ...draft, agent: { ...draft.agent, developer_name: v } })} error={errors["agent.developer_name"]} />
              <Text label="Label" value={draft.agent.label} onChange={(v) => onChange({ ...draft, agent: { ...draft.agent, label: v } })} error={errors["agent.label"]} />
              <Text label="Target API version" mono value={draft.agent.target_api_version} onChange={(v) => onChange({ ...draft, agent: { ...draft.agent, target_api_version: v } })} error={errors["agent.target_api_version"]} />
            </div>
            <Text label="Purpose" multiline value={draft.agent.purpose} onChange={(v) => onChange({ ...draft, agent: { ...draft.agent, purpose: v } })} error={errors["agent.purpose"]} />
          </CardBody>
        </Card>
      </Section>

      <Section title="Topics / components" description="Units of agent behaviour. Each carries instructions, the data it needs and the actions it may call.">
        {errors["components"] ? <Alert tone="danger" live>{errors["components"]}</Alert> : null}
        {draft.components.map((c, i) => (
          <ComponentEditor
            key={i}
            c={c}
            index={i}
            actionKeys={actionKeys}
            errors={errors}
            onChange={(nc) => onChange({ ...draft, components: draft.components.map((x, j) => (j === i ? nc : x)) })}
            onRemove={() => onChange({ ...draft, components: draft.components.filter((_, j) => j !== i) })}
          />
        ))}
        <Button icon={<Plus aria-hidden className="h-4 w-4" />} onClick={() => onChange({ ...draft, components: [...draft.components, newComponent()] })}>
          Add component
        </Button>
      </Section>

      <Section title="Actions" description="Capabilities the agent can invoke. Any action that changes data must require explicit user confirmation.">
        {draft.actions.map((a, i) => (
          <ActionEditor
            key={i}
            a={a}
            index={i}
            errors={errors}
            onChange={(na) => onChange({ ...draft, actions: draft.actions.map((x, j) => (j === i ? na : x)) })}
            onRemove={() => onChange({ ...draft, actions: draft.actions.filter((_, j) => j !== i), components: draft.components.map((c) => ({ ...c, actions: c.actions.filter((k) => k !== a.key) })) })}
          />
        ))}
        <Button icon={<Plus aria-hidden className="h-4 w-4" />} onClick={() => onChange({ ...draft, actions: [...draft.actions, newAction()] })}>
          Add action
        </Button>
      </Section>

      <Section title="Guardrails" description="Hard behavioural limits the agent must respect.">
        <Card>
          <CardBody>
            <StringList legend="Guardrails" itemLabel="Guardrail" addLabel="Add guardrail" items={draft.guardrails} onChange={(v) => onChange({ ...draft, guardrails: v })} errors={errors} path="guardrails" />
          </CardBody>
        </Card>
      </Section>

      <Section title="Assumptions" description="Metadata the design assumes but could not verify against the org snapshot.">
        {draft.assumptions.map((a, i) => (
          <div key={i} className="grid gap-3 rounded-md border border-line p-3 lg:grid-cols-[3fr_1fr_auto] lg:items-start">
            <Text label="Statement" value={a.statement} onChange={(v) => onChange({ ...draft, assumptions: draft.assumptions.map((x, j) => (j === i ? { ...x, statement: v } : x)) })} error={errors[`assumptions.${i}.statement`]} />
            <Text label="Area" value={a.area} onChange={(v) => onChange({ ...draft, assumptions: draft.assumptions.map((x, j) => (j === i ? { ...x, area: v } : x)) })} error={errors[`assumptions.${i}.area`]} />
            <div className="pt-6">
              <RemoveButton label={`Remove assumption ${i + 1}`} onClick={() => onChange({ ...draft, assumptions: draft.assumptions.filter((_, j) => j !== i) })} />
            </div>
          </div>
        ))}
        <Button size="sm" icon={<Plus aria-hidden className="h-3.5 w-3.5" />} onClick={() => onChange({ ...draft, assumptions: [...draft.assumptions, { statement: "", area: "metadata" }] })}>
          Add assumption
        </Button>
      </Section>

      <Section title="Unresolved questions" description="Open questions. A blocking question prevents approval.">
        {draft.unresolved_questions.map((q, i) => (
          <div key={i} className="grid gap-3 rounded-md border border-line p-3 lg:grid-cols-[1fr_auto_auto] lg:items-start">
            <Text label="Question" value={q.question} onChange={(v) => onChange({ ...draft, unresolved_questions: draft.unresolved_questions.map((x, j) => (j === i ? { ...x, question: v } : x)) })} error={errors[`unresolved_questions.${i}.question`]} />
            <div className="pt-6">
              <Checkbox label="Blocking" checked={q.blocking} onChange={(e) => onChange({ ...draft, unresolved_questions: draft.unresolved_questions.map((x, j) => (j === i ? { ...x, blocking: e.target.checked } : x)) })} />
            </div>
            <div className="pt-5">
              <RemoveButton label={`Remove question ${i + 1}`} onClick={() => onChange({ ...draft, unresolved_questions: draft.unresolved_questions.filter((_, j) => j !== i) })} />
            </div>
          </div>
        ))}
        <Button size="sm" icon={<Plus aria-hidden className="h-3.5 w-3.5" />} onClick={() => onChange({ ...draft, unresolved_questions: [...draft.unresolved_questions, { question: "", blocking: false }] })}>
          Add question
        </Button>
      </Section>
    </div>
  );
}

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { asBoolean, asRecord, asRecordArray, asString, asStringArray } from "@/lib/narrow";

function List({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-faint">{title}</h4>
      <ul className="list-disc space-y-1 pl-5 text-sm">
        {items.map((t, i) => (
          <li key={i}>{t}</li>
        ))}
      </ul>
    </div>
  );
}

/** Structured view of the Stage-1 requirement analysis. All strings are rendered as plain text (untrusted data). */
export function AnalysisView({ analysis }: { analysis: Record<string, unknown> }) {
  const a = asRecord(analysis);
  const topics = asRecordArray(a["topics"]);
  const actions = asRecordArray(a["actions"]);
  const ambiguities = asRecordArray(a["ambiguities"]);
  const blocking = ambiguities.filter((x) => asBoolean(x["blocking"]) === true);

  return (
    <div className="space-y-4">
      {blocking.length > 0 ? (
        <Alert tone="danger" title={`${blocking.length} blocking ambiguit${blocking.length === 1 ? "y" : "ies"}`} live>
          Spec generation is blocked until these are resolved. Clarify the requirement and re-run the analysis, or edit the analysis to resolve them.
        </Alert>
      ) : null}
      <Card>
        <CardHeader title="Business objective" as="h3" />
        <CardBody className="space-y-4">
          <p className="text-sm">{asString(a["business_objective"]) ?? "—"}</p>
          <List title="Personas" items={asStringArray(a["personas"])} />
        </CardBody>
      </Card>
      <Card>
        <CardHeader title={`Topics (${topics.length})`} as="h3" />
        <CardBody className="space-y-3">
          {topics.length === 0 ? <p className="text-sm text-muted">No topics extracted.</p> : null}
          {topics.map((t, i) => (
            <div key={i} className="rounded-md border border-line p-3">
              <p className="text-sm font-semibold">{asString(t["name"])}</p>
              <p className="text-sm text-muted">{asString(t["purpose"])}</p>
              {asStringArray(t["required_objects"]).length > 0 ? (
                <p className="mt-1.5 flex flex-wrap gap-1">
                  {asStringArray(t["required_objects"]).map((o) => (
                    <Badge key={o}>{o}</Badge>
                  ))}
                </p>
              ) : null}
            </div>
          ))}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title={`Actions (${actions.length})`} as="h3" />
        <CardBody className="space-y-3">
          {actions.length === 0 ? <p className="text-sm text-muted">No actions extracted.</p> : null}
          {actions.map((x, i) => (
            <div key={i} className="rounded-md border border-line p-3">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm font-semibold">{asString(x["name"])}</p>
                {asBoolean(x["mutates_data"]) ? <Badge tone="warning">changes data</Badge> : <Badge>read-only</Badge>}
                {asBoolean(x["requires_confirmation"]) ? <Badge tone="info">needs confirmation</Badge> : null}
              </div>
              <p className="text-sm text-muted">{asString(x["description"])}</p>
            </div>
          ))}
        </CardBody>
      </Card>
      <Card>
        <CardBody className="grid gap-5 md:grid-cols-2">
          <List title="Business rules" items={asStringArray(a["business_rules"])} />
          <List title="Exception scenarios" items={asStringArray(a["exception_scenarios"])} />
          <List title="Security restrictions" items={asStringArray(a["security_restrictions"])} />
          <List title="Success criteria" items={asStringArray(a["success_criteria"])} />
          <List title="Out of scope" items={asStringArray(a["out_of_scope"])} />
        </CardBody>
      </Card>
      <Card>
        <CardHeader title={`Ambiguities (${ambiguities.length})`} as="h3" />
        <CardBody className="space-y-3">
          {ambiguities.length === 0 ? <p className="text-sm text-muted">The analysis found no open questions.</p> : null}
          {ambiguities.map((x, i) => (
            <div key={i} className="rounded-md border border-line p-3">
              <div className="flex items-center gap-2">
                {asBoolean(x["blocking"]) ? <Badge tone="danger">blocking</Badge> : <Badge tone="warning">open</Badge>}
                <p className="text-sm font-medium">{asString(x["question"])}</p>
              </div>
              {asString(x["why_it_matters"]) ? <p className="mt-1 text-[13px] text-muted">{asString(x["why_it_matters"])}</p> : null}
            </div>
          ))}
        </CardBody>
      </Card>
    </div>
  );
}

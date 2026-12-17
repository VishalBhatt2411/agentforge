"use client";

import Link from "next/link";
import { ChecksumView } from "@/components/ChecksumView";
import { EnvironmentBadge } from "@/components/EnvironmentBadge";
import { StatusBadge } from "@/components/StatusBadge";
import { Table, TD, TH, THead, TR } from "@/components/ui/table";
import { useMemberLookup, useProjectLookup } from "@/features/common/lookups";
import { formatRelative } from "@/lib/format";

export interface DeploymentRowData {
  id: string;
  status: string;
  org_type: string;
  package_checksum: string;
  project_id: string;
  created_at: string;
  submitted_at: string | null;
  requested_by?: string;
}

/** Shared by Dashboard (cards), Deployments, Approvals and the project workspace. */
export function DeploymentTable({ rows, caption, showRequester = false }: { rows: DeploymentRowData[]; caption: string; showRequester?: boolean }) {
  const projectName = useProjectLookup();
  const memberName = useMemberLookup();
  return (
    <Table aria-label={caption}>
      <THead>
        <tr>
          <TH>Deployment</TH>
          <TH>Project</TH>
          <TH>Target</TH>
          {showRequester ? <TH className="max-sm:hidden">Requested by</TH> : null}
          <TH className="max-sm:hidden">Package</TH>
          <TH>Status</TH>
          <TH className="max-sm:hidden">Created</TH>
        </tr>
      </THead>
      <tbody>
        {rows.map((d) => (
          <TR key={d.id}>
            <TD>
              <Link href={`/deployments/${d.id}`} className="font-medium text-accent-fg hover:underline">
                {d.id.slice(0, 8)}
              </Link>
            </TD>
            <TD>
              <Link href={`/projects/${d.project_id}`} className="hover:underline">
                {projectName(d.project_id)}
              </Link>
            </TD>
            <TD>
              <EnvironmentBadge orgType={d.org_type} size="sm" />
            </TD>
            {showRequester ? <TD className="max-sm:hidden">{memberName(d.requested_by)}</TD> : null}
            <TD className="max-sm:hidden">
              <ChecksumView checksum={d.package_checksum} />
            </TD>
            <TD>
              <StatusBadge status={d.status} />
            </TD>
            <TD className="whitespace-nowrap text-muted max-sm:hidden">{formatRelative(d.submitted_at ?? d.created_at)}</TD>
          </TR>
        ))}
      </tbody>
    </Table>
  );
}

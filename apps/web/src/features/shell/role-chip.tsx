import { Badge } from "@/components/ui/badge";
import { ROLE_DESCRIPTIONS, type Role } from "@/lib/permissions";

export function RoleChip({ role }: { role: Role }) {
  return (
    <Badge tone="accent" title={ROLE_DESCRIPTIONS[role]} aria-label={`Your role: ${role}`}>
      {role}
    </Badge>
  );
}

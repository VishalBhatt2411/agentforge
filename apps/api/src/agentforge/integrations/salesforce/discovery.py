"""Allow-listed, bounded, metadata-only org discovery (Doc 1 §9.3). Never reads customer record data.

Each section fails independently: a failure becomes a warning and the snapshot is ``partial`` — the design stage
then treats the missing evidence as *unknown*, never as present (CLAUDE.md §2).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from agentforge.integrations.salesforce.client import SalesforceClient
from agentforge.integrations.salesforce.errors import SalesforceAuthError, SalesforceError

log = logging.getLogger(__name__)

DEFAULT_OBJECTS = ("Account", "Opportunity", "Task")
MAX_EXTRA_OBJECTS = 15
MAX_FIELDS_PER_OBJECT = 600
MAX_ITEMS = 500
_API_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,60}(__c)?$")
# Probe names for Agentforce readiness. Heuristic: presence of these Tooling sObjects (verify on a live org — M10).
AGENTFORCE_SIGNALS = (
    "AiAuthoringBundle",
    "AiAgentDefinition",
    "GenAiPlannerDefinition",
    "BotDefinition",
    "GenAiFunction",
)


@dataclass
class Inventory:
    sf_org_id: str
    api_version: str
    objects: list[dict[str, Any]] = field(default_factory=list)
    flows: list[dict[str, Any]] = field(default_factory=list)
    apex_actions: list[dict[str, Any]] = field(default_factory=list)
    permission_sets: list[dict[str, Any]] = field(default_factory=list)
    agentforce: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if not self.objects and not self.flows and not self.apex_actions and not self.permission_sets:
            return "failed"
        return "partial" if self.warnings else "complete"


def _prov(sf_org_id: str, api_version: str, when: str) -> dict[str, str]:
    return {"source_org": sf_org_id, "discovered_at": when, "api_version": api_version}


def _describe_summary(raw: dict[str, Any], prov: dict[str, str]) -> dict[str, Any]:
    fields = []
    for f in (raw.get("fields") or [])[:MAX_FIELDS_PER_OBJECT]:
        fields.append(
            {
                "name": f.get("name"),
                "label": f.get("label"),
                "type": f.get("type"),
                "required": bool(
                    not f.get("nillable", True)
                    and f.get("createable", False)
                    and not f.get("defaultedOnCreate", False)
                ),
                "createable": bool(f.get("createable")),
                "updateable": bool(f.get("updateable")),
                "length": f.get("length"),
                "reference_to": f.get("referenceTo") or [],
            }
        )
    record_types = [
        {
            "name": r.get("developerName"),
            "label": r.get("name"),
            "active": r.get("active"),
            "default": r.get("defaultRecordTypeMapping"),
        }
        for r in (raw.get("recordTypeInfos") or [])
        if not r.get("master")
    ]
    return {
        "name": raw.get("name"),
        "label": raw.get("label"),
        "custom": bool(raw.get("custom")),
        "access": {  # reflects the *connected identity's* access, not the end users' (design must not assume equality)
            "queryable": bool(raw.get("queryable")),
            "createable": bool(raw.get("createable")),
            "updateable": bool(raw.get("updateable")),
            "deletable": bool(raw.get("deletable")),
        },
        "fields": fields,
        "fields_truncated": len(raw.get("fields") or []) > MAX_FIELDS_PER_OBJECT,
        "record_types": record_types,
        "provenance": prov,
    }


def discover(
    client: SalesforceClient, *, sf_org_id: str, extra_objects: list[str] | None = None
) -> Inventory:
    when = datetime.now(UTC).isoformat(timespec="seconds")
    inv = Inventory(sf_org_id=sf_org_id, api_version=client.api_version)
    prov = _prov(sf_org_id, client.api_version, when)

    extras = [o for o in (extra_objects or []) if _API_NAME.match(o)][:MAX_EXTRA_OBJECTS]
    for name in dict.fromkeys([*DEFAULT_OBJECTS, *extras]):
        try:
            inv.objects.append(_describe_summary(client.describe(name), prov))
        except SalesforceAuthError:
            raise
        except SalesforceError as exc:
            inv.warnings.append(f"describe {name} failed (HTTP {exc.status}, {exc.error_code or 'error'})")

    for key, kind, bucket in (("flows", "flow", inv.flows), ("apex", "apex", inv.apex_actions)):
        try:
            for a in client.invocable_actions(kind)[:MAX_ITEMS]:
                bucket.append(
                    {
                        "name": a.get("name"),
                        "label": a.get("label"),
                        "type": a.get("type", kind),
                        "provenance": prov,
                    }
                )
        except SalesforceAuthError:
            raise
        except SalesforceError as exc:
            inv.warnings.append(f"invocable {key} actions unavailable (HTTP {exc.status})")

    try:
        for r in client.query(
            f"SELECT Id, Name, Label, IsCustom, NamespacePrefix FROM PermissionSet WHERE IsOwnedByProfile = false LIMIT {MAX_ITEMS}"
        ):
            inv.permission_sets.append(
                {
                    "name": r.get("Name"),
                    "label": r.get("Label"),
                    "custom": bool(r.get("IsCustom")),
                    "namespace": r.get("NamespacePrefix"),
                    "provenance": prov,
                }
            )
    except SalesforceAuthError:
        raise
    except SalesforceError as exc:
        inv.warnings.append(f"permission sets unavailable (HTTP {exc.status})")

    inv.agentforce = _readiness(client, prov, inv.warnings)
    return inv


def _readiness(client: SalesforceClient, prov: dict[str, str], warnings: list[str]) -> dict[str, Any]:
    """Heuristic preflight. 'ready' requires the v68+ authoring model to be visible; anything else is reported honestly."""
    try:
        names = set(client.tooling_sobjects())
    except SalesforceAuthError:
        raise
    except SalesforceError as exc:
        warnings.append(f"agentforce readiness probe failed (HTTP {exc.status})")
        return {
            "status": "unknown",
            "signals": {},
            "note": "Tooling API unavailable to the connected user.",
            "provenance": prov,
        }
    signals = {n: n in names for n in AGENTFORCE_SIGNALS}
    major = float(client.api_version)
    if major >= 68.0 and signals.get("AiAuthoringBundle"):
        status = "ready"
    elif any(signals.values()):
        status = "partial"
    else:
        status = "not_detected"
    return {
        "status": status,
        "signals": signals,
        "api_version": client.api_version,
        "adapter_family": "v68_plus" if major >= 68.0 else "legacy_v67_or_earlier",
        "note": "Heuristic based on Tooling API sObject visibility; confirm entitlement in Setup (see PROGRESS.md M10).",
        "provenance": prov,
    }

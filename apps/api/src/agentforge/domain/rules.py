"""Deterministic design rules (FR-015…FR-018). The AI proposes a spec; *these* rules decide whether it may be approved.

Pure functions over (:class:`AgentSpec`, :class:`InventoryFacts`). No I/O, no framework imports.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from agentforge.domain.spec import AgentSpec

MIN_SUPPORTED_API_MAJOR = 68
_SENSITIVE_FIELD = re.compile(
    r"(ssn|social_?sec|password|passwd|secret|token|api_?key|credit_?card|card_?number|iban|passport)", re.I
)


class Severity(StrEnum):
    ERROR = "error"  # blocks approval
    WARNING = "warning"  # must be acknowledged by a human reading the report; does not block
    INFO = "info"


@dataclass(frozen=True)
class Finding:
    severity: Severity
    code: str
    message: str
    path: str = ""

    def as_dict(self) -> dict[str, str]:
        return {
            "severity": self.severity.value,
            "code": self.code,
            "message": self.message,
            "path": self.path,
        }


@dataclass(frozen=True)
class InventoryFacts:
    """What the org is known to contain. ``available=False`` means *unknown*, never "empty"."""

    available: bool = False
    objects: dict[str, frozenset[str]] = field(default_factory=dict)  # object -> field names
    flows: frozenset[str] = frozenset()
    apex_actions: frozenset[str] = frozenset()
    readiness: str = "unknown"
    partial: bool = False

    @classmethod
    def from_snapshot(cls, snapshot: dict[str, Any] | None) -> InventoryFacts:
        if not snapshot or snapshot.get("status") in (None, "failed", "running"):
            return cls()
        return cls(
            available=True,
            objects={
                o["name"]: frozenset(f["name"] for f in o.get("fields", []))
                for o in snapshot.get("objects", [])
            },
            flows=frozenset(f["name"] for f in snapshot.get("flows", [])),
            apex_actions=frozenset(a["name"] for a in snapshot.get("apex_actions", [])),
            readiness=str((snapshot.get("agentforce") or {}).get("status", "unknown")),
            partial=snapshot.get("status") == "partial",
        )


def _api_major(version: str) -> int:
    try:
        return int(version.split(".", maxsplit=1)[0])
    except ValueError:
        return 0


def evaluate(spec: AgentSpec, inv: InventoryFacts) -> list[Finding]:
    out: list[Finding] = []
    add = out.append

    if _api_major(spec.agent.target_api_version) < MIN_SUPPORTED_API_MAJOR:
        add(
            Finding(
                Severity.ERROR,
                "API_VERSION_UNSUPPORTED",
                f"API version {spec.agent.target_api_version} predates the supported authoring model (v{MIN_SUPPORTED_API_MAJOR}.0+). "
                "Use an org on a newer release.",
                "agent.target_api_version",
            )
        )
    for i, q in enumerate(spec.unresolved_questions):
        if q.blocking:
            add(
                Finding(
                    Severity.ERROR,
                    "BLOCKING_QUESTION",
                    f"Unresolved blocking question: {q.question}",
                    f"unresolved_questions[{i}]",
                )
            )
    if not inv.available:
        add(
            Finding(
                Severity.WARNING,
                "INVENTORY_UNAVAILABLE",
                "No completed org discovery was used. Object, field and action availability is unverified.",
                "",
            )
        )
    elif inv.partial:
        add(
            Finding(
                Severity.WARNING,
                "INVENTORY_PARTIAL",
                "Org discovery was partial; some metadata may be missing from this review.",
                "",
            )
        )
    if inv.available and inv.readiness in {"not_detected", "partial"}:
        add(
            Finding(
                Severity.WARNING,
                "AGENTFORCE_READINESS",
                f"Agentforce readiness probe reported '{inv.readiness}'. Confirm the org is entitled before deploying.",
                "",
            )
        )

    action_keys = {a.key for a in spec.actions}
    used = {k for c in spec.components for k in c.actions}
    for a in spec.actions:
        p = f"actions[{a.key}]"
        if a.mutates_data and not a.requires_confirmation:
            add(
                Finding(
                    Severity.ERROR,
                    "MUTATION_WITHOUT_CONFIRMATION",
                    f"'{a.key}' changes data without confirmation.",
                    p,
                )
            )
        if a.reuse_existing:
            known = inv.flows | inv.apex_actions
            if inv.available and a.reuse_existing not in known:
                add(
                    Finding(
                        Severity.ERROR,
                        "REUSE_TARGET_MISSING",
                        f"'{a.key}' reuses '{a.reuse_existing}', which does not exist in the discovered org.",
                        p,
                    )
                )
        elif a.implementation in {"flow", "apex"}:
            add(
                Finding(
                    Severity.WARNING,
                    "CUSTOM_LOGIC_NOT_GENERATED",
                    f"'{a.key}' needs a custom {a.implementation.title()}. AgentForge does not generate it; it must exist in the "
                    "org before the agent can use it.",
                    p,
                )
            )
        if a.key not in used:
            add(
                Finding(
                    Severity.WARNING,
                    "ACTION_UNUSED",
                    f"Action '{a.key}' is not attached to any component.",
                    p,
                )
            )
    for c in spec.components:
        cp = f"components[{c.key}]"
        for ref in c.actions:
            if ref not in action_keys:
                add(
                    Finding(
                        Severity.ERROR, "ACTION_UNKNOWN", f"Component references unknown action '{ref}'.", cp
                    )
                )
        for d in c.data_requirements:
            dp = f"{cp}.data[{d.object}]"
            if inv.available:
                known_fields = inv.objects.get(d.object)
                if known_fields is None:
                    sev = Severity.ERROR if d.provenance == "verified" else Severity.WARNING
                    add(
                        Finding(
                            sev,
                            "OBJECT_NOT_FOUND",
                            f"Object '{d.object}' was not found in the discovered org.",
                            dp,
                        )
                    )
                else:
                    for f in d.fields:
                        if f not in known_fields:
                            sev = Severity.ERROR if d.provenance == "verified" else Severity.WARNING
                            add(
                                Finding(
                                    sev,
                                    "FIELD_NOT_FOUND",
                                    f"Field '{d.object}.{f}' was not found in the discovered org.",
                                    dp,
                                )
                            )
            for f in d.fields:
                if _SENSITIVE_FIELD.search(f):
                    add(
                        Finding(
                            Severity.WARNING,
                            "SENSITIVE_FIELD",
                            f"'{d.object}.{f}' looks sensitive. Confirm the agent should expose it.",
                            dp,
                        )
                    )
        if not c.actions and not c.data_requirements:
            add(
                Finding(
                    Severity.INFO,
                    "COMPONENT_EMPTY",
                    f"Component '{c.key}' has no data or actions; it can only converse.",
                    cp,
                )
            )
    if spec.assumptions:
        add(
            Finding(
                Severity.INFO,
                "ASSUMPTIONS",
                f"{len(spec.assumptions)} assumption(s) recorded; review before approving.",
                "",
            )
        )
    return out


def blocking(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.severity is Severity.ERROR]

"""Spec → deterministic package: render → hash every file → package checksum (the identity approvals bind to)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agentforge.domain.checksum import CHECKSUM_VERSION, package_checksum, sha256_hex
from agentforge.domain.spec import AgentSpec
from agentforge.templates import renderer
from agentforge.templates.registry import TemplateDef


@dataclass(frozen=True)
class BuiltPackage:
    files: dict[str, bytes]
    manifest: dict[str, Any]
    checksum: str
    size_bytes: int
    template_set: dict[str, str]


def render_context(spec: AgentSpec, *, spec_version: int) -> dict[str, Any]:
    data = spec.model_dump(mode="json")
    return {
        "agent": data["agent"],
        "components": data["components"],
        "actions": data["actions"],
        "actions_by_key": {a["key"]: a for a in data["actions"]},
        "guardrails": data["guardrails"],
        "assumptions": data["assumptions"],
        "unresolved_questions": data["unresolved_questions"],
        "generated": {"spec_version": spec_version},
    }


def build(spec: AgentSpec, template: TemplateDef, *, spec_version: int) -> BuiltPackage:
    rendered = renderer.render(template, render_context(spec, spec_version=spec_version))
    files = {p: d for p, (d, _kind) in rendered.items()}
    hashes = {p: sha256_hex(d) for p, d in files.items()}
    template_set = {template.key: template.version}
    api_version = spec.agent.target_api_version
    manifest = {
        "checksum_version": CHECKSUM_VERSION,
        "api_version": api_version,
        "templates": template_set,
        "files": [
            {"path": p, "kind": rendered[p][1], "sha256": hashes[p], "size": len(files[p])}
            for p in sorted(files)
        ],
    }
    return BuiltPackage(
        files=files,
        manifest=manifest,
        size_bytes=sum(len(d) for d in files.values()),
        template_set=template_set,
        checksum=package_checksum(files=hashes, api_version=api_version, template_set=template_set),
    )


def verify_files(
    files: dict[str, bytes], *, api_version: str, template_set: dict[str, str], expected_checksum: str
) -> bool:
    """Recompute the checksum from bytes (used by the worker immediately before execution)."""
    hashes = {p: sha256_hex(d) for p, d in files.items()}
    return (
        package_checksum(files=hashes, api_version=api_version, template_set=template_set)
        == expected_checksum
    )

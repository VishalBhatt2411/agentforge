"""Deterministic static validation of a generated package (FR-024…FR-027). Pure: bytes in, check results out."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any

from agentforge.domain.checksum import package_checksum, sha256_hex

VALIDATOR_VERSION = "static-1"
_SECRET_PATTERNS = {
    "salesforce_session_id": re.compile(r"\b00D[A-Za-z0-9]{12,15}![A-Za-z0-9_.]{20,}"),
    "bearer_token": re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{20,}"),
    "private_key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "generic_secret_assignment": re.compile(
        r"(?i)\b(password|secret|api[_-]?key|client[_-]?secret)\s*[:=]\s*[\"']?[A-Za-z0-9/+_\-]{12,}"
    ),
}


@dataclass(frozen=True)
class Check:
    name: str
    status: str  # pass | fail | warn
    detail: str = ""
    path: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"name": self.name, "status": self.status, "detail": self.detail, "path": self.path}


def run_static(
    *,
    files: dict[str, bytes],
    manifest: dict[str, Any],
    expected_checksum: str,
    developer_name: str,
    api_version: str,
    unverified_templates: bool,
) -> list[Check]:
    out: list[Check] = []
    add = out.append
    listed = {f["path"]: f for f in manifest.get("files", [])}

    missing = sorted(set(listed) - set(files))
    extra = sorted(set(files) - set(listed))
    mismatched = sorted(p for p in set(listed) & set(files) if sha256_hex(files[p]) != listed[p]["sha256"])
    if missing or extra or mismatched:
        add(Check("manifest_matches_files", "fail", f"missing={missing} extra={extra} modified={mismatched}"))
    else:
        add(Check("manifest_matches_files", "pass", f"{len(files)} files verified"))

    hashes = {p: sha256_hex(d) for p, d in files.items()}
    templates = dict(manifest.get("templates", {}))
    recomputed = package_checksum(files=hashes, api_version=api_version, template_set=templates)
    add(
        Check(
            "package_checksum",
            "pass" if recomputed == expected_checksum else "fail",
            "" if recomputed == expected_checksum else "recomputed checksum differs from the recorded one",
        )
    )

    for path, data in sorted(files.items()):
        if path.endswith(".json"):
            try:
                json.loads(data)
                add(Check("json_wellformed", "pass", path=path))
            except ValueError as exc:
                add(Check("json_wellformed", "fail", str(exc)[:200], path))
        elif path.endswith(".xml"):
            text = data.decode("utf-8", "replace")
            if re.search(r"<!(DOCTYPE|ENTITY)", text, re.I):
                add(Check("xml_wellformed", "fail", "DOCTYPE/ENTITY declarations are not allowed", path))
                continue
            try:
                ET.fromstring(text)  # noqa: S314 - DOCTYPE/ENTITY rejected above
                add(Check("xml_wellformed", "pass", path=path))
            except ET.ParseError as exc:
                add(Check("xml_wellformed", "fail", str(exc)[:200], path))

    bundle_dir = f"force-app/main/default/aiAuthoringBundles/{developer_name}/"
    script = files.get(f"{bundle_dir}{developer_name}.agent")
    meta = files.get(f"{bundle_dir}{developer_name}.bundle-meta.xml")
    if script is None or meta is None:
        add(
            Check(
                "bundle_layout", "fail", f"expected {bundle_dir}{developer_name}.agent and .bundle-meta.xml"
            )
        )
    else:
        add(Check("bundle_layout", "pass", bundle_dir))
        text = script.decode("utf-8", "replace")
        if re.search(rf'^\s*developer_name:\s*"{re.escape(developer_name)}"\s*$', text, re.M):
            add(Check("agent_identity", "pass", developer_name))
        else:
            add(Check("agent_identity", "fail", "config.developer_name does not match the bundle name"))
        topics = re.findall(r"^topic\s+([a-z][a-z0-9_]*):", text, re.M)
        add(
            Check(
                "has_topics",
                "pass" if topics else "fail",
                f"{len(topics)} topic(s)" if topics else "no topics defined",
            )
        )

    findings = [
        f"{name}@{path}"
        for path, data in sorted(files.items())
        for name, rx in _SECRET_PATTERNS.items()
        if rx.search(data.decode("utf-8", "replace"))
    ]
    add(Check("no_secrets", "fail" if findings else "pass", ", ".join(findings[:10])))
    add(Check("api_version", "pass" if re.match(r"^\d{2}\.0$", api_version) else "fail", api_version))
    if unverified_templates:
        add(
            Check(
                "template_verification",
                "warn",
                "Templates are unverified: CLI validation against a real org must pass before this package can be deployed.",
            )
        )
    return out


def summarize(checks: list[Check]) -> dict[str, Any]:
    failed = [c for c in checks if c.status == "fail"]
    return {
        "validator": VALIDATOR_VERSION,
        "passed": not failed,
        "failed": len(failed),
        "warnings": sum(c.status == "warn" for c in checks),
        "checks": [c.as_dict() for c in checks],
    }

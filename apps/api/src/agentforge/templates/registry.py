"""Template library loader + DB registry sync (ADR-0010).

The library on disk is the source of truth; the ``templates`` table pins each (key, version) to a ``source_checksum`` so
generation can prove the files it renders are the files that were registered. Template versions are immutable: changing
a file requires a new version.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agentforge.core.config import get_settings
from agentforge.core.errors import AgentForgeError, PreconditionFailed
from agentforge.db.models import Template
from agentforge.domain.checksum import canonical_json, normalize_text, sha256_hex

_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
_KEY = re.compile(r"^[a-z][a-z0-9_.]{2,98}$")


class TemplateIntegrityError(AgentForgeError):
    status_code = 409
    code = "TEMPLATE_DRIFT"


@dataclass(frozen=True)
class TemplateDef:
    key: str
    version: str
    family: str
    agent_family: str
    api_min: str
    api_max: str
    verification: str
    manifest: dict[str, Any]
    input_schema: dict[str, Any]
    directory: Path
    source_checksum: str

    def supports_api(self, api_version: str) -> bool:
        return float(self.api_min) <= float(api_version) <= float(self.api_max)


def library_root() -> Path:
    configured = get_settings().template_library_path
    if configured:
        return Path(configured)
    # apps/api/src/agentforge/templates/registry.py -> repo root is parents[5]
    return Path(__file__).resolve().parents[5] / "template-library"


def _source_checksum(directory: Path) -> str:
    files = {
        p.relative_to(directory).as_posix(): sha256_hex(normalize_text(p.read_bytes()))
        for p in sorted(directory.rglob("*"))
        if p.is_file()
    }
    return sha256_hex(canonical_json(files))


def load_definition(directory: Path) -> TemplateDef:
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    key, version = str(manifest["template_key"]), str(manifest["version"])
    if not _KEY.match(key) or not _VERSION.match(version):
        raise ValueError(f"invalid template identity in {directory}")
    for f in manifest["files"]:
        target = (directory / f["template"]).resolve()
        if directory.resolve() not in target.parents or not target.is_file():
            raise ValueError(f"template file outside its family or missing: {f['template']}")
    schema = json.loads((directory / manifest["input_schema"]).read_text(encoding="utf-8"))
    return TemplateDef(
        key=key,
        version=version,
        family=manifest["family"],
        agent_family=manifest["agent_family"],
        api_min=manifest["api_min"],
        api_max=manifest["api_max"],
        verification=manifest.get("verification", "unverified"),
        manifest=manifest,
        input_schema=schema,
        directory=directory,
        source_checksum=_source_checksum(directory),
    )


def load_library(root: Path | None = None) -> list[TemplateDef]:
    base = root or library_root()
    if not base.is_dir():
        return []
    return [load_definition(m.parent) for m in sorted(base.glob("*/manifest.json"))]


def sync_registry(session: Session, root: Path | None = None) -> list[str]:
    """Register library templates. Run with the *owner* role (the app roles can only SELECT from ``templates``)."""
    changed: list[str] = []
    for d in load_library(root):
        row = session.execute(
            select(Template).where(Template.template_key == d.key, Template.version == d.version)
        ).scalar_one_or_none()
        if row is None:
            session.add(
                Template(
                    template_key=d.key,
                    version=d.version,
                    family=d.family,
                    agent_family=d.agent_family,
                    api_min=d.api_min,
                    api_max=d.api_max,
                    status="active",
                    verification="unverified",
                    verified_with={},
                    manifest=d.manifest,
                    input_schema=d.input_schema,
                    source_checksum=d.source_checksum,
                )
            )
            changed.append(f"{d.key}@{d.version}")
        elif row.source_checksum != d.source_checksum:
            raise TemplateIntegrityError(
                f"{d.key}@{d.version} changed on disk but its version was not bumped. Template versions are immutable.",
            )
    session.flush()
    return changed


def load_pinned(row: Template, root: Path | None = None) -> TemplateDef:
    """Load the on-disk definition for a registered template and prove it is byte-identical to what was registered."""
    base = root or library_root()
    for m in base.glob("*/manifest.json"):
        d = load_definition(m.parent)
        if d.key == row.template_key and d.version == row.version:
            if d.source_checksum != row.source_checksum:
                raise TemplateIntegrityError(
                    f"Template {d.key}@{d.version} on disk does not match the registered checksum."
                )
            return TemplateDef(**{**d.__dict__, "verification": row.verification})
    raise PreconditionFailed(
        f"Template {row.template_key}@{row.version} is registered but missing from the library.",
        code="TEMPLATE_MISSING",
    )


def _vtuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def select_template(session: Session, *, family: str, agent_family: str, api_version: str) -> Template:
    rows = session.execute(
        select(Template).where(
            Template.family == family, Template.agent_family == agent_family, Template.status == "active"
        )
    ).scalars()
    eligible = [r for r in rows if float(r.api_min) <= float(api_version) <= float(r.api_max)]
    if not eligible:
        raise PreconditionFailed(
            f"No active template supports family '{family}' on API {api_version}.",
            code="NO_COMPATIBLE_TEMPLATE",
            details={"family": family, "api_version": api_version},
        )
    return max(eligible, key=lambda r: _vtuple(r.version))

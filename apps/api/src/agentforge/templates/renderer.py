"""Sandboxed Jinja2 renderer. Templates come only from the pinned, checksum-verified library; context is schema-validated.

LLM-influenced strings reach templates only through escaping filters (``ys`` / ``oneline`` / ``xml``) so a hostile value
cannot add structure (keys, XML elements, extra lines) to generated files.
"""

from __future__ import annotations

import re
from typing import Any

import jsonschema
from jinja2 import StrictUndefined
from jinja2.exceptions import SecurityError, TemplateError
from jinja2.sandbox import SandboxedEnvironment

from agentforge.core.errors import ValidationFailed
from agentforge.domain.checksum import normalize_text
from agentforge.templates.registry import TemplateDef

MAX_FILE_BYTES = 256 * 1024
MAX_FILES = 200
MAX_TOTAL_BYTES = 5 * 1024 * 1024
_PATH_OK = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.\-]*)*$")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u2028\u2029]")


def _clean(value: Any) -> str:
    return _CONTROL.sub(" ", str(value))


def f_ys(value: Any) -> str:
    """A YAML/JSON double-quoted scalar (JSON strings are valid YAML double-quoted scalars)."""
    import json

    return json.dumps(_clean(value), ensure_ascii=False)


def f_oneline(value: Any) -> str:
    return re.sub(r"\s+", " ", _clean(value)).strip()


def f_xml(value: Any) -> str:
    return (
        _clean(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def make_environment(template: TemplateDef) -> SandboxedEnvironment:
    from jinja2 import FileSystemLoader

    env = SandboxedEnvironment(
        loader=FileSystemLoader(str(template.directory)),
        undefined=StrictUndefined,
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.filters.update({"ys": f_ys, "oneline": f_oneline, "xml": f_xml})
    return env


def validate_path(path: str) -> str:
    if not _PATH_OK.match(path) or ".." in path.split("/") or len(path) > 200:
        raise ValidationFailed(
            f"Template produced an unsafe output path: {path!r}", code="TEMPLATE_UNSAFE_PATH"
        )
    return path


def render(template: TemplateDef, context: dict[str, Any]) -> dict[str, tuple[bytes, str]]:
    """Return ``{path: (bytes, kind)}``. Raises :class:`ValidationFailed` on any template or input problem."""
    try:
        jsonschema.validate(context, template.input_schema)
    except jsonschema.ValidationError as exc:
        raise ValidationFailed(
            f"Spec does not satisfy the template input schema: {exc.message}",
            code="TEMPLATE_INPUT_INVALID",
            details={"path": [str(p) for p in exc.absolute_path]},
        ) from exc
    env = make_environment(template)
    ctx = {
        **context,
        "template": {"key": template.key, "version": template.version, "verification": template.verification},
    }
    out: dict[str, tuple[bytes, str]] = {}
    total = 0
    try:
        for spec in template.manifest["files"]:
            path = validate_path(env.from_string(spec["output"]).render(**ctx))
            if path in out:
                raise ValidationFailed(
                    f"Two templates produced the same file: {path}", code="TEMPLATE_DUPLICATE_PATH"
                )
            data = normalize_text(env.get_template(spec["template"]).render(**ctx).encode("utf-8"))
            if len(data) > MAX_FILE_BYTES:
                raise ValidationFailed(
                    f"Generated file {path} exceeds {MAX_FILE_BYTES} bytes.", code="TEMPLATE_OUTPUT_TOO_LARGE"
                )
            total += len(data)
            out[path] = (data, spec["kind"])
    except SecurityError as exc:
        raise ValidationFailed(
            "Template attempted a forbidden operation.", code="TEMPLATE_SANDBOX_VIOLATION"
        ) from exc
    except TemplateError as exc:
        raise ValidationFailed(f"Template rendering failed: {exc}", code="TEMPLATE_RENDER_FAILED") from exc
    if len(out) > MAX_FILES or total > MAX_TOTAL_BYTES:
        raise ValidationFailed("Generated package exceeds size limits.", code="TEMPLATE_OUTPUT_TOO_LARGE")
    return out

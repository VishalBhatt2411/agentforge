"""Structured JSON logging with secret redaction and correlation context."""

from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
organization_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "organization_id", default=None
)
job_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("job_id", default=None)
deployment_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("deployment_id", default=None)

REDACTED = "[REDACTED]"

_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)((?:access|refresh|id)[_-]?token['\"]?\s*[:=]\s*['\"]?)[A-Za-z0-9._~+/=!-]{8,}"),
    re.compile(
        r"(?i)((?:client[_-]?secret|api[_-]?key|password|secret|authorization)['\"]?\s*[:=]\s*['\"]?)[^\s'\",}]{4,}"
    ),
    re.compile(r"(?i)(SF_ACCESS_TOKEN=)\S+"),
    re.compile(r"(?i)(sid=)[A-Za-z0-9!._-]{12,}"),
    re.compile(
        r"\b00D[A-Za-z0-9]{12,15}![A-Za-z0-9._]{20,}"
    ),  # raw Salesforce session ids (whole match is secret)
    re.compile(r"(?i)(code_verifier['\"]?\s*[:=]\s*['\"]?)[A-Za-z0-9._~-]{16,}"),
]
_SENSITIVE_KEYS = re.compile(r"(?i)(token|secret|password|authorization|api[_-]?key|verifier|credential)")


def redact(text: str) -> str:
    for pat in _PATTERNS:
        text = pat.sub(lambda m: (m.group(1) if m.lastindex else "") + REDACTED, text)
    return text


def redact_obj(value: Any) -> Any:
    """Recursively redact a JSON-like structure (keys that look sensitive are blanked)."""
    if isinstance(value, dict):
        return {k: (REDACTED if _SENSITIVE_KEYS.search(str(k)) else redact_obj(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_obj(v) for v in value]
    if isinstance(value, str):
        return redact(value)
    return value


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact(record.getMessage())
            record.args = None
        except Exception:
            record.msg = REDACTED
            record.args = None
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_var.get(),
            "organization_id": organization_id_var.get(),
            "job_id": job_id_var.get(),
            "deployment_id": deployment_id_var.get(),
        }
        if record.exc_info:
            payload["exception"] = redact(self.formatException(record.exc_info))
        extra = getattr(record, "extra_fields", None)
        if extra:
            payload.update(redact_obj(extra))
        return json.dumps({k: v for k, v in payload.items() if v is not None}, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RedactingFilter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    logging.getLogger("uvicorn.access").handlers[:] = []
    logging.getLogger("httpx").setLevel(logging.WARNING)

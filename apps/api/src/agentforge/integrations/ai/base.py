"""AI provider port (ADR-0009). Providers return *JSON*; callers validate it. Nothing here writes Salesforce metadata."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class LlmError(Exception):
    """Provider/transport failure (retryable by the job runner)."""


class LlmInvalidOutput(Exception):
    """The model never produced output matching the schema, even after repair attempts."""

    def __init__(self, message: str, *, attempts: int) -> None:
        super().__init__(message)
        self.attempts = attempts


@dataclass(frozen=True)
class LlmRequest:
    prompt_id: str
    system: str
    user: str
    schema_name: str
    json_schema: dict[str, Any]
    max_tokens: int = 4096
    # Structured, already-sanitised inputs for the offline provider. Real providers only see ``system``/``user``.
    context: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LlmResult:
    data: dict[str, Any]
    provider: str
    model: str
    usage: dict[str, int] = field(default_factory=dict)


class LlmProvider(Protocol):
    name: str
    model: str

    def complete_json(self, request: LlmRequest) -> LlmResult: ...

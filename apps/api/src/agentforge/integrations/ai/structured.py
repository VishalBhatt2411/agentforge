"""Validated structured generation: schema → provider → Pydantic validation → bounded repair retries."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from agentforge.integrations.ai.base import LlmInvalidOutput, LlmProvider, LlmRequest, LlmResult

M = TypeVar("M", bound=BaseModel)


@dataclass(frozen=True)
class StructuredOutcome[T: BaseModel]:
    value: T
    result: LlmResult
    attempts: int
    input_sha256: str
    output_sha256: str


def _json_schema(model: type[BaseModel]) -> dict[str, Any]:
    return model.model_json_schema()


def sha256_json(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


def structured_call(
    provider: LlmProvider,
    *,
    prompt_id: str,
    system: str,
    user: str,
    model_cls: type[M],
    context: dict[str, Any] | None = None,
    max_repair_retries: int = 2,
    max_tokens: int = 4096,
) -> StructuredOutcome[M]:
    """Call the model and *validate before use*. Invalid output is fed back (errors only, never the raw output
    echoed into a privileged position) for up to ``max_repair_retries`` repairs, then we fail closed."""
    schema = _json_schema(model_cls)
    input_hash = sha256_json({"p": prompt_id, "s": system, "u": user, "c": context or {}})
    prompt_user = user
    last_error = ""
    for attempt in range(1, max_repair_retries + 2):
        result = provider.complete_json(
            LlmRequest(
                prompt_id=prompt_id,
                system=system,
                user=prompt_user,
                schema_name=model_cls.__name__,
                json_schema=schema,
                max_tokens=max_tokens,
                context=context or {},
            )
        )
        try:
            value = model_cls.model_validate(result.data)
        except ValidationError as exc:
            last_error = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:8])
            prompt_user = (
                f"{user}\n\nYour previous output failed schema validation with these errors: {last_error}. "
                "Return a corrected JSON object that satisfies the schema."
            )
            continue
        return StructuredOutcome(
            value=value,
            result=result,
            attempts=attempt,
            input_sha256=input_hash,
            output_sha256=sha256_json(result.data),
        )
    raise LlmInvalidOutput(
        f"Model output did not match the {model_cls.__name__} schema: {last_error}",
        attempts=max_repair_retries + 1,
    )

"""Anthropic provider. Forces a single tool call whose ``input_schema`` is our JSON Schema, so output is JSON by construction.

UNVERIFIED against the live API in the authoring environment (no key/network policy) — covered by contract tests with a
fake SDK client; prove it on a real key in M10 (docs/PROGRESS.md).
"""

from __future__ import annotations

from typing import Any

from agentforge.integrations.ai.base import LlmError, LlmRequest, LlmResult


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self, *, api_key: str, model: str, client: Any | None = None, timeout: float = 120.0
    ) -> None:
        self.model = model
        if client is not None:
            self._client = client
        else:
            import anthropic

            self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=2)

    def complete_json(self, request: LlmRequest) -> LlmResult:
        tool = {
            "name": "emit_result",
            "description": f"Return the {request.schema_name} as structured JSON.",
            "input_schema": request.json_schema,
        }
        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=request.max_tokens,
                system=request.system,
                messages=[{"role": "user", "content": request.user}],
                tools=[tool],
                tool_choice={"type": "tool", "name": "emit_result"},
            )
        except Exception as exc:
            raise LlmError(f"{type(exc).__name__}: provider call failed") from exc
        for block in getattr(response, "content", []):
            if getattr(block, "type", None) == "tool_use" and getattr(block, "name", None) == "emit_result":
                data = block.input
                if isinstance(data, dict):
                    usage = getattr(response, "usage", None)
                    return LlmResult(
                        data=data,
                        provider=self.name,
                        model=self.model,
                        usage={
                            "input_tokens": int(getattr(usage, "input_tokens", 0) or 0),
                            "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
                        },
                    )
        raise LlmError("Provider returned no structured output")

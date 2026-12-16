from __future__ import annotations

from agentforge.core.config import get_settings
from agentforge.integrations.ai.base import LlmProvider

_override: LlmProvider | None = None


def set_provider(provider: LlmProvider | None) -> None:
    """Test seam."""
    global _override  # noqa: PLW0603
    _override = provider


def get_provider() -> LlmProvider:
    if _override is not None:
        return _override
    s = get_settings()
    if s.llm_provider == "anthropic":
        from agentforge.integrations.ai.anthropic_provider import AnthropicProvider

        if s.llm_api_key is None:
            raise RuntimeError("LLM_PROVIDER=anthropic requires LLM_API_KEY")
        return AnthropicProvider(api_key=s.llm_api_key.get_secret_value(), model=s.llm_model)
    from agentforge.integrations.ai.heuristic import HeuristicProvider

    return HeuristicProvider()

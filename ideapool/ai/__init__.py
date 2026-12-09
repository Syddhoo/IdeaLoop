"""AI layer. The provider is chosen by AI_PROVIDER in .env ("gemini" or "claude").

Everything else in the app talks to `get_provider()`, so switching providers is a
configuration change only.
"""
from functools import lru_cache

from ideapool import config
from ideapool.ai.base import AIError, AINotConfiguredError, AIProvider

__all__ = ["AIError", "AINotConfiguredError", "AIProvider", "get_provider", "provider_label"]


@lru_cache(maxsize=1)
def get_provider() -> AIProvider:
    name = config.AI_PROVIDER
    if name == "gemini":
        from ideapool.ai.gemini_provider import GeminiProvider
        return GeminiProvider(
            api_key=config.GEMINI_API_KEY, model=config.GEMINI_MODEL,
            fallback_models=config.GEMINI_FALLBACK_MODELS,
        )
    if name == "claude":
        from ideapool.ai.claude_provider import ClaudeProvider
        return ClaudeProvider(
            model=config.CLAUDE_MODEL, api_key=config.ANTHROPIC_API_KEY, effort=config.CLAUDE_EFFORT
        )
    raise AINotConfiguredError(f"Unknown AI_PROVIDER '{name}'. Use 'gemini' or 'claude'.")


def provider_label() -> str:
    """Provider and model from config, without creating a client (safe when keys are missing)."""
    model = {"gemini": config.GEMINI_MODEL, "claude": config.CLAUDE_MODEL}.get(config.AI_PROVIDER, "?")
    return f"{config.AI_PROVIDER.title()} · {model}"

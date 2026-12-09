"""Anthropic Claude provider (anthropic SDK) using structured outputs."""
import anthropic

from ideapool.ai.base import AIError, AINotConfiguredError, T


class ClaudeProvider:
    name = "claude"

    def __init__(self, model: str, api_key: str = "", effort: str = "medium"):
        self.model = model
        self._effort = effort
        # With no key, the SDK uses the profile stored by `ant auth login`.
        self._client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()

    def generate(self, system: str, prompt: str, schema: type[T]) -> T:
        try:
            response = self._client.beta.messages.parse(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_format=schema,
                output_config={"effort": self._effort},
                # If a safety classifier declines, the API retries on a fallback model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.AuthenticationError as e:
            raise AINotConfiguredError(
                "Claude rejected the credentials. Run `ant auth login` or set ANTHROPIC_API_KEY in .env."
            ) from e
        except anthropic.RateLimitError as e:
            raise AIError("Claude rate limit reached. Wait a moment, then retry.") from e
        except anthropic.APIStatusError as e:
            raise AIError(f"Claude API error ({e.status_code}): {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise AIError("Could not reach the Claude API. Check your network connection.") from e
        except anthropic.AnthropicError as e:  # e.g. no credentials found at all
            raise AINotConfiguredError(f"Claude is not configured: {e}") from e

        if response.stop_reason == "refusal":
            raise AIError("Claude declined to analyze this idea.")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise AIError("Claude's response was incomplete. Please retry.")
        return response.parsed_output

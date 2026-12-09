"""Google Gemini provider (google-genai SDK) using JSON structured output.

Resilience for the free tier: each request has a timeout, a busy model (503/500) is
retried once, and if the main model stays busy or hits its quota (429) the backup
models from GEMINI_FALLBACK_MODELS are tried in order.
"""
import time

from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from ideapool.ai.base import AIError, AINotConfiguredError, T

REQUEST_TIMEOUT_MS = 45_000
RETRY_DELAY_S = 3
BUSY_CODES = {500, 503, 504}
RETRY_CODES = {500, 503}  # a timeout (504) is not retried on the same model


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str, fallback_models: list[str] | None = None):
        if not api_key:
            raise AINotConfiguredError(
                "Gemini is selected but GEMINI_API_KEY is not set. Get a free key at "
                "https://aistudio.google.com/apikey and add it to your .env file."
            )
        self.model = model
        self.fallback_models = [m for m in (fallback_models or []) if m and m != model]
        self.served_model = model  # the model that answered the last request
        self._client = genai.Client(
            api_key=api_key, http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS)
        )

    def generate(self, system: str, prompt: str, schema: type[T]) -> T:
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_schema=schema,
        )
        last_error: Exception | None = None
        for model in [self.model, *self.fallback_models]:
            for attempt in range(2):
                try:
                    response = self._client.models.generate_content(
                        model=model, contents=prompt, config=config
                    )
                    self.served_model = model
                    return self._parse(response, schema)
                except AIError:
                    raise
                except errors.APIError as e:
                    last_error = e
                    if e.code in (401, 403) or "API key" in str(e):
                        raise AINotConfiguredError(
                            "Gemini rejected the API key. Check GEMINI_API_KEY in .env."
                        ) from e
                    if e.code in RETRY_CODES and attempt == 0:
                        time.sleep(RETRY_DELAY_S)
                        continue  # retry the same model once
                    if e.code in BUSY_CODES or e.code in (404, 429):
                        break  # try the next model
                    raise AIError(f"Gemini API error ({e.code}): {e}") from e
                except Exception as e:  # network trouble: timeout, dropped connection...
                    last_error = e
                    break  # try the next model

        tried = ", ".join([self.model, *self.fallback_models])
        code = getattr(last_error, "code", None)
        if code == 429:
            raise AIError(f"Gemini free-tier quota reached for {tried}. Wait a minute, then retry.") from last_error
        if code is None and last_error is not None:
            raise AIError(
                f"Could not get a response from Gemini (tried {tried}): {type(last_error).__name__}. "
                "Check your connection and retry."
            ) from last_error
        if code == 404:
            raise AIError(f"Gemini model not found ({tried}). Check GEMINI_MODEL in .env.") from last_error
        raise AIError(
            f"Gemini is busy right now (tried {tried}). This is usually temporary; retry in a minute."
        ) from last_error

    @staticmethod
    def _parse(response: types.GenerateContentResponse, schema: type[T]) -> T:
        if isinstance(response.parsed, schema):
            return response.parsed
        if not response.text:
            raise AIError("Gemini returned an empty response (it may have been blocked by a safety filter).")
        try:
            return schema.model_validate_json(response.text)
        except ValidationError as e:
            raise AIError("Gemini's response did not match the expected format. Please retry.") from e

"""The interface every AI provider implements, and the errors they raise."""
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class AIError(Exception):
    """A user-facing AI failure (rate limit, bad key, refusal...). The message is shown in the UI."""


class AINotConfiguredError(AIError):
    """The selected provider has no credentials or an unknown name."""


class AIProvider(Protocol):
    name: str
    model: str

    def generate(self, system: str, prompt: str, schema: type[T]) -> T:
        """Run one prompt and return the reply parsed into `schema`."""
        ...

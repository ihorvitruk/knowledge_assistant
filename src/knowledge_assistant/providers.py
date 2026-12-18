"""Model providers (ADR 0013): where a chat call goes, and what the place can do besides.

Every provider speaks the OpenAI-compatible chat protocol, so `llm.py` reads the answer the same way from
all of them. A provider is a name, an address, a key (None when it needs none), a timeout and its own words
for errors. What only some providers can do, like loading a model into memory or saying how much memory it
takes, is an optional capability: a provider without it answers "unknown" (None) and never raises.

Step 23 has one provider, Ollama. The registry is `get_provider`; a new provider is a new entry in it.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import openai

from knowledge_assistant.config import PROVIDERS, Settings

DIAGNOSTIC_TIMEOUT_SECONDS = 3


class LLMError(Exception):
    """The model could not be reached or refused the request; the text says what to do."""


@dataclass(frozen=True)
class LoadedModel:
    size_bytes: int
    gpu_bytes: int
    context_length: int | None
    runner: str | None


@dataclass(frozen=True)
class Provider:
    """A server that answers the OpenAI-compatible chat call. This base class is the plain case: no extras."""

    name: str
    base_url: str
    api_key: str
    timeout_seconds: float
    label: str = "the model server"  # how errors call it
    online: bool = False  # the question and the passages leave the laptop (story 9.3 marks these)

    # --- the chat call -----------------------------------------------------

    def client(self) -> openai.OpenAI:
        # max_retries=0: a retry would hide a problem and distort the timings
        return openai.OpenAI(base_url=self.base_url, api_key=self.api_key, timeout=self.timeout_seconds, max_retries=0)

    def async_client(self) -> openai.AsyncOpenAI:
        return openai.AsyncOpenAI(
            base_url=self.base_url, api_key=self.api_key, timeout=self.timeout_seconds, max_retries=0
        )

    @contextmanager
    def translate_errors(self, model: str) -> Iterator[None]:
        """Turn the errors of the OpenAI client into an LLMError that says what to do."""
        try:
            yield
        except openai.APIConnectionError as error:
            raise LLMError(f"cannot reach {self.label} at {self.base_url}: {str(error).rstrip('.')}. {self.start_hint}") from error
        except openai.APIStatusError as error:
            message = error.message
            if error.status_code == 404 and "model" in message.lower() and "not found" in message.lower():
                raise LLMError(self.model_missing(model)) from error
            raise LLMError(f"{self.label} answered with an error: {message}") from error
        except openai.OpenAIError as error:
            raise LLMError(f"the answer from {self.label} was cut short: {error}") from error

    @property
    def start_hint(self) -> str:
        return "Is it running, and is the address right?"

    def model_missing(self, model: str) -> str:
        return f"the model '{model}' was not found at {self.label}. Check its name in the model list."

    # --- listing -----------------------------------------------------------

    def list_models(self) -> list[str]:
        """The names of the models the provider offers (the standard `GET /models`). Raises LLMError."""
        with self.translate_errors(""):
            return sorted(model.id for model in self.client().models.list())

    # --- optional capabilities: None means "this provider cannot, or does not say" ------------

    @property
    def can_load_models(self) -> bool:
        return False

    def loaded_model_info(self, model: str) -> LoadedModel | None:
        return None

    def load_model(self, model: str, clock: Callable[[], float]) -> float | None:
        return None

    def unload_model(self, model: str) -> None:
        return None


@dataclass(frozen=True)
class OllamaProvider(Provider):
    """Ollama: the standard chat call, plus its own API for the model list, the memory and loading."""

    label: str = "Ollama"

    @property
    def root(self) -> str:
        return self.base_url.rstrip("/").removesuffix("/v1")

    @property
    def start_hint(self) -> str:
        return "Is it running? Open the Ollama app or run: ollama serve"

    def model_missing(self, model: str) -> str:
        return f"the model '{model}' is not installed in Ollama. Get it with: ollama pull {model}"

    def list_models(self) -> list[str]:
        """The installed models (Ollama's own `/api/tags`, with the tags the picker shows)."""
        try:
            with urllib.request.urlopen(f"{self.root}/api/tags", timeout=DIAGNOSTIC_TIMEOUT_SECONDS) as reply:
                models = json.load(reply).get("models", [])
            return sorted(model["name"] for model in models)
        except (OSError, ValueError, AttributeError, KeyError, TypeError) as error:
            raise LLMError(
                f"cannot list the models of Ollama at {self.root}: {error}. Is it running? Open the Ollama app or run: ollama serve"
            ) from error

    @property
    def can_load_models(self) -> bool:
        return True

    def loaded_model_info(self, model: str) -> LoadedModel | None:
        """Ask Ollama how much memory the model takes (`/api/ps`). None when it cannot be asked or the model is not loaded."""
        names = {model, model if ":" in model else f"{model}:latest"}
        try:
            with urllib.request.urlopen(f"{self.root}/api/ps", timeout=DIAGNOSTIC_TIMEOUT_SECONDS) as reply:
                models = json.load(reply).get("models", [])
        except (OSError, ValueError, AttributeError):
            return None

        for loaded in models:
            if loaded.get("name") in names or loaded.get("model") in names:
                if "size" not in loaded:
                    return None
                return LoadedModel(
                    size_bytes=loaded["size"],
                    gpu_bytes=loaded.get("size_vram", 0),
                    context_length=loaded.get("context_length"),
                    runner=loaded.get("runner"),
                )
        return None

    def _post(self, payload: dict) -> dict:
        """POST to Ollama's own `/api/generate`: used only to load and unload a model."""
        request = urllib.request.Request(
            f"{self.root}/api/generate", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            raise LLMError(
                f"Ollama answered {error.code} for the model '{payload['model']}': is it installed? ollama pull {payload['model']}"
            ) from error
        except (OSError, ValueError) as error:
            raise LLMError(f"cannot reach Ollama at {self.root}: {error}. {self.start_hint}") from error

    def load_model(self, model: str, clock: Callable[[], float]) -> float:
        """Load a model with an empty prompt; the seconds the request took (a few ms if it was loaded already)."""
        started = clock()
        self._post({"model": model, "prompt": "", "stream": False})
        return clock() - started

    def unload_model(self, model: str) -> None:
        """Free the model's memory now (keep it for 0 seconds), so the next model is measured alone."""
        self._post({"model": model, "prompt": "", "stream": False, "keep_alive": 0})


def get_provider(settings: Settings, name: str | None = None) -> Provider:
    """The provider called `name` (the configured default when None), built from the settings."""
    name = name or settings.llm.provider
    if name == "ollama":
        ollama = settings.ollama
        return OllamaProvider(
            name="ollama",
            base_url=ollama.base_url,
            api_key="ollama",  # the client needs a key; Ollama ignores it
            timeout_seconds=ollama.timeout_seconds,
        )
    raise LLMError(f"unknown provider '{name}'; the providers are: {', '.join(PROVIDERS)}")


def custom_provider(settings: Settings, base_url: str, api_key: str | None = None) -> Provider:
    """Any other OpenAI-compatible server (the eval judge's `judge_base_url`)."""
    return Provider(
        name="custom",
        base_url=base_url,
        api_key=api_key or "none",
        timeout_seconds=settings.ollama.timeout_seconds,
        label="the judge's server",
    )


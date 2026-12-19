"""Model providers (ADR 0013): where a chat call goes, and what the place can do besides.

Every provider speaks the OpenAI-compatible chat protocol, so `llm.py` reads the answer the same way from
all of them. A provider is a name, an address, a key (None when it needs none), a timeout and its own words
for errors. What only some providers can do, like loading a model into memory or saying how much memory it
takes, is an optional capability: a provider without it answers "unknown" (None) and never raises.

Two providers so far: Ollama (local, step 23) and Gemini through Google AI Studio (online, step 24). The registry
is `get_provider`; a new provider is a new entry in it. A key is held in the provider only: it is left out of its
`repr`, and every error text is scrubbed of it before it is shown.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import openai

from knowledge_assistant.config import PROVIDERS, Settings

DIAGNOSTIC_TIMEOUT_SECONDS = 3

_next_slot: dict[str, float] = {}  # when the next request to a provider may go out, by provider and address
_slot_lock = threading.Lock()


class LLMError(Exception):
    """The model could not be reached or refused the request; the text says what to do."""


class QuotaError(LLMError):
    """The provider refused for a rate limit or a used-up quota (HTTP 429): a run can tell this from any other failure."""


class NoFreeQuota(QuotaError):
    """The provider has no free quota at all for this model (Google's 429 with `limit: 0`); waiting will not help."""

    def __init__(self, message: str, model: str):
        super().__init__(message)
        self.model = model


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
    api_key: str = field(repr=False)  # never shown: not in repr, not in errors
    timeout_seconds: float
    label: str = "the model server"  # how errors call it
    online: bool = False  # the question and the passages leave the laptop (story 9.3 marks these)
    min_interval_seconds: float = 0.0  # pacing: the least time between two requests (a free tier's requests per minute); 0 = none

    # --- pacing --------------------------------------------------------------

    def reserve_wait(self, clock: Callable[[], float] = time.monotonic) -> float:
        """Book the next slot and say how long to wait for it. Requests asked together get slots one gap apart."""
        if self.min_interval_seconds <= 0:
            return 0.0
        key = f"{self.name}@{self.base_url}"
        with _slot_lock:
            now = clock()
            slot = max(now, _next_slot.get(key, now))
            _next_slot[key] = slot + self.min_interval_seconds
        return slot - now

    def wait_turn(self) -> None:
        """Sleep until this request's slot (at once when there is no pacing)."""
        wait = self.reserve_wait()
        if wait > 0:
            time.sleep(wait)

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
            raise LLMError(self.scrub(f"cannot reach {self.label} at {self.base_url}: {str(error).rstrip('.')}. {self.start_hint}")) from error
        except openai.APIStatusError as error:
            message = error_text(error)
            explained = self.explain_status(error.status_code, message, model)
            if explained:
                if self.is_no_quota(error.status_code, message):
                    raise NoFreeQuota(self.scrub(explained), model) from error
                if error.status_code == 429:
                    raise QuotaError(self.scrub(explained)) from error
                raise LLMError(self.scrub(explained)) from error
            if error.status_code == 404 and "model" in message.lower() and "not found" in message.lower():
                raise LLMError(self.model_missing(model)) from error
            raise LLMError(self.scrub(f"{self.label} answered with an error: {message}")) from error
        except openai.OpenAIError as error:
            raise LLMError(self.scrub(f"the answer from {self.label} was cut short: {error}")) from error

    def scrub(self, text: str) -> str:
        """The text without the key, whatever the server echoed back."""
        # Only an online provider has a real key; the local placeholder key ("ollama") is a word that appears in normal texts.
        return text.replace(self.api_key, "***") if self.online and self.api_key else text

    def explain_status(self, status: int, message: str, model: str) -> str | None:
        """A provider's own plain words for an HTTP error; None leaves the generic text."""
        return None

    def is_no_quota(self, status: int, message: str) -> bool:
        """Whether this error says the model has no quota at all (not a limit that passes)."""
        return False

    def reasoning_effort(self, thinking: str | None, model: str = "") -> str | None:
        """The `reasoning_effort` value to send for the asked thinking level (a provider may not accept every level)."""
        return thinking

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


# Words in a model name that mark a model which does not write text. Google's list holds them all together.
NOT_TEXT_MODELS = ("embedding", "image", "banana", "tts", "transcribe", "live", "omni", "veo", "imagen", "audio", "video", "music", "lyria", "computer-use", "robotics")


@dataclass(frozen=True)
class GeminiProvider(Provider):
    """Google AI Studio over its OpenAI-compatible endpoint: an online provider with a key, quotas and a model list to filter."""

    label: str = "Google AI Studio"
    online: bool = True
    models_cache: Path = Path("library/models-cache.json")
    models_cache_seconds: float = 24 * 3600.0
    clock: Callable[[], float] = field(default=time.time, repr=False)  # replaceable so tests can age the cache

    @property
    def start_hint(self) -> str:
        return "Check the internet connection and the address in [gemini] base_url."

    def model_missing(self, model: str) -> str:
        return f"the model '{model}' was not found at Google AI Studio. Pick a name from the model list."

    def reasoning_effort(self, thinking: str | None, model: str = "") -> str | None:
        if model.lower().startswith("gemma"):
            return None  # Gemma answers 400 "Thinking level is not supported for this model" to any level (step 26)
        # Gemini 3 and newer cannot switch thinking off, and "none" is refused there; "low" is the lowest level they all accept.
        return "low" if thinking == "none" else thinking

    def is_no_quota(self, status: int, message: str) -> bool:
        return status == 429 and "limit: 0" in message

    def explain_status(self, status: int, message: str, model: str) -> str | None:
        if status in (400, 401, 403) and ("api key" in message.lower() or status in (401, 403)):
            return (
                f"Google AI Studio did not accept the key ({status}). Put a valid key from https://aistudio.google.com/apikey "
                "in secrets.toml, as [gemini] api_key = \"...\", or in the environment variable KA_GEMINI__API_KEY."
            )
        if status in (500, 502, 503, 504):
            return (
                f"Google AI Studio could not answer ({status}): {message.rstrip('.')}. The call was not retried. "
                "This is on Google's side and often passes in a minute; ask again, or choose another model."
            )
        if self.is_no_quota(status, message):
            # Google reports a free-tier limit of 0 for a model that has no free quota at all (a new or preview model): not a burst.
            return (
                f"Google AI Studio has no free quota for the model '{model}' (429, limit: 0). Waiting will not help. "
                "Choose another model, or use a paid project."
            )
        if status == 429:
            return (
                "Google AI Studio refused the request: the free quota or the rate limit is used up (429). "
                "The call was not retried. Wait a minute and ask again; a limit per day resets at midnight Pacific time. "
                "Or choose another model, or use a paid project, or the local model (provider = \"ollama\")."
            )
        return None

    def list_models(self) -> list[str]:
        """The text models (the standard `GET /models`, filtered), kept in a file for `[gemini] models_cache_hours`."""
        cached = self._read_cache()
        if cached is not None:
            return cached
        with self.translate_errors(""):
            names = sorted({_short_name(model.id) for model in self.client().models.list()})
        names = [name for name in names if is_text_model(name)]
        self._write_cache(names)
        return names

    def _read_cache(self) -> list[str] | None:
        try:
            saved = json.loads(self.models_cache.read_text())
            fresh = self.clock() - float(saved["saved_at"]) < self.models_cache_seconds
            if saved["base_url"] == self.base_url and fresh and isinstance(saved["models"], list):
                return [str(name) for name in saved["models"]]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def _write_cache(self, names: list[str]) -> None:
        """The list only: the cache file never holds the key."""
        try:
            self.models_cache.parent.mkdir(parents=True, exist_ok=True)
            self.models_cache.write_text(json.dumps({"saved_at": self.clock(), "base_url": self.base_url, "models": names}, indent=1))
        except OSError:
            pass  # a cache that cannot be written only costs one more call


def error_text(error: openai.APIStatusError) -> str:
    """The message of an error answer. Google sends its errors as a list (`[{"error": {...}}]`), which the client cannot read, so it is read here."""
    body = error.body
    if isinstance(body, list) and body:
        body = body[0]
    if isinstance(body, dict):
        inner = body.get("error", body)
        if isinstance(inner, dict) and inner.get("message"):
            return str(inner["message"])
    return error.message


def _short_name(model_id: str) -> str:
    """Google's own API names a model `models/<name>`; the chat call wants `<name>`."""
    return model_id.removeprefix("models/")


def is_text_model(name: str) -> bool:
    """Whether the model writes text: a Gemini or Gemma model without an image, audio, video or embedding word in its name."""
    lowered = name.lower()
    return lowered.startswith(("gemini", "gemma")) and not any(word in lowered for word in NOT_TEXT_MODELS)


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
    if name == "gemini":
        gemini = settings.gemini
        if gemini.api_key is None or not gemini.api_key.get_secret_value().strip():
            raise LLMError(
                "no Gemini key. Create one at https://aistudio.google.com/apikey and put it in secrets.toml "
                "(copy secrets.example.toml), as [gemini] api_key = \"...\", or set the environment variable KA_GEMINI__API_KEY."
            )
        return GeminiProvider(
            name="gemini",
            base_url=gemini.base_url,
            api_key=gemini.api_key.get_secret_value().strip(),
            timeout_seconds=gemini.timeout_seconds,
            models_cache=gemini.models_cache,
            models_cache_seconds=gemini.models_cache_hours * 3600.0,
            min_interval_seconds=gemini.min_seconds_between_requests,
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



# --- what the model picker shows (story 9.3) ---------------------------------------

# How the picker names a provider and whether its models are online. Static, so an unavailable provider can still be drawn.
PROVIDER_FACTS = {"ollama": ("Ollama (this computer)", False), "gemini": ("Google AI Studio (Gemini)", True)}


@dataclass(frozen=True)
class ProviderStatus:
    """One provider as the picker shows it: can it answer now, which models it has, and, if not, what to do."""

    name: str
    label: str
    online: bool
    available: bool
    models: list[str]
    hint: str = ""
    blocked: dict[str, str] = field(default_factory=dict)  # models listed but known to have no free quota: name -> why


NO_QUOTA_HINT = "No free quota for this model (Google answered 429 with limit: 0), so a question to it fails. Choose another model, or use a paid project."


def provider_status(settings: Settings, name: str, no_quota: frozenset[str] | set[str] = frozenset()) -> ProviderStatus:
    """Ask a provider what it can do now. Never raises: a provider that cannot answer is `available=False` with a hint in plain words.

    `no_quota` are models that answered "no free quota" since the server started (Google's list does not say it); they are listed as `blocked`.
    """
    label, online = PROVIDER_FACTS[name]

    def unavailable(hint: str) -> ProviderStatus:
        return ProviderStatus(name, label, online, False, [], hint)

    try:
        provider = get_provider(settings, name)  # no key: the error says which key goes in which file
        provider_models = models = provider.list_models()
    except LLMError as error:
        if name == "ollama":
            return unavailable(f"Ollama is not running at {settings.ollama.base_url}. Open the Ollama app or run: ollama serve")
        text = str(error)
        return unavailable(text[:1].upper() + text[1:])
    if not models:
        if name == "ollama":
            return unavailable("Ollama is running but has no models. Install one, for example: ollama pull <model name>")
        return unavailable(f"{label} lists no text models for this key.")
    blocked = {model: NO_QUOTA_HINT for model in no_quota} if name == "gemini" else {}
    models = [model for model in models if model not in blocked]
    blocked = {model: hint for model, hint in blocked.items() if model in provider_models}
    if not models:
        return unavailable(f"Every listed model of {label} has no free quota right now. Use a paid project, or the local model.")
    return ProviderStatus(name, label, online, True, models, "", blocked)


def provider_statuses(settings: Settings, no_quota: frozenset[str] | set[str] = frozenset()) -> list[ProviderStatus]:
    """Every provider the code knows, in the order of `PROVIDERS`."""
    return [provider_status(settings, name, no_quota) for name in PROVIDERS]

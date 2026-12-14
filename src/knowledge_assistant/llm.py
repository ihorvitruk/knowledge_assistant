"""Talking to the language model through the OpenAI-compatible API (ADR 0002).

Our code only uses `POST /v1/chat/completions`, the standard OpenAI call, so
moving from Ollama to another server later is a change of address in the
config. The one exception is `loaded_model_info`, a diagnostic that asks Ollama
how much memory the model takes; it is optional and never used to answer.
"""

import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import openai

from knowledge_assistant import tracing
from knowledge_assistant.config import Settings

DIAGNOSTIC_TIMEOUT_SECONDS = 3


class LLMError(Exception):
    """The model could not be reached or refused the request; the text says what to do."""


@dataclass(frozen=True)
class Generation:
    """One answer from the model, with the numbers that describe how it was made."""

    text: str
    thinking_characters: int = 0
    prompt_tokens: int | None = None
    cached_prompt_tokens: int | None = None
    completion_tokens: int | None = None
    seconds_to_first_token: float | None = None  # a thinking or an answer token
    seconds_to_first_answer_token: float | None = None
    seconds_total: float = 0.0

    @property
    def tokens_per_second(self) -> float | None:
        """Speed of writing: the tokens after the first one, over the time they took."""
        tokens = self.completion_tokens
        if tokens is None or tokens < 2 or self.seconds_to_first_token is None:
            return None
        window = self.seconds_total - self.seconds_to_first_token
        if window <= 0:
            return None
        return (tokens - 1) / window


@dataclass(frozen=True)
class LoadedModel:
    size_bytes: int
    gpu_bytes: int
    context_length: int | None
    runner: str | None


def stream_chat(
    settings: Settings,
    messages: list[dict],
    *,
    thinking: str | None = None,
    on_text: Callable[[str], None] | None = None,
    clock: Callable[[], float] = time.perf_counter,
    trace_name: str = "answer",
) -> Generation:
    """Send a chat to the model and read the answer as a stream of small pieces.

    Streaming is how we measure the time to the first token. `on_text` is called
    with each piece of the answer as it arrives. `thinking` is the standard
    `reasoning_effort` level ("none" turns thinking off); None leaves the
    model's default. `clock` is replaceable so tests can script the time.
    """
    with tracing.span(trace_name, kind="generation", model=settings.ollama.answer_model, input=messages) as step:
        generation = _stream_chat(settings, messages, thinking, on_text, clock)
        _trace_generation(step, generation, thinking)
        return generation


def _trace_generation(step, generation: Generation, thinking: str | None) -> None:
    step.output(generation.text)
    step.usage(prompt_tokens=generation.prompt_tokens, completion_tokens=generation.completion_tokens)
    step.first_token_after(generation.seconds_to_first_token)
    step.metadata(
        reasoning_effort=thinking,
        thinking_characters=generation.thinking_characters,
        cached_prompt_tokens=generation.cached_prompt_tokens,
        seconds_total=round(generation.seconds_total, 2),
        seconds_to_first_token=generation.seconds_to_first_token and round(generation.seconds_to_first_token, 2),
        seconds_to_first_answer_token=generation.seconds_to_first_answer_token
        and round(generation.seconds_to_first_answer_token, 2),
    )


class _Reader:
    """Collects the chunks of one streamed answer: the text, the first-token times and the usage numbers.

    The synchronous `stream_chat` (the command line, the evals) and the asynchronous `astream_chat` (the API,
    which must be cancellable) read the same chunks, so the counting lives here once.
    """

    def __init__(self, on_text: Callable[[str], None] | None, clock: Callable[[], float]):
        self._on_text = on_text
        self._clock = clock
        self._start = clock()
        self.text = ""
        self.thinking_characters = 0
        self.first_token = self.first_answer_token = None
        self.prompt_tokens = self.cached_tokens = self.completion_tokens = None

    def feed(self, chunk) -> None:
        if chunk.usage is not None:
            self.prompt_tokens = chunk.usage.prompt_tokens
            self.completion_tokens = chunk.usage.completion_tokens
            details = chunk.usage.prompt_tokens_details
            self.cached_tokens = details.cached_tokens if details else None
        if not chunk.choices:
            return

        delta = chunk.choices[0].delta
        thought = getattr(delta, "reasoning", None) or getattr(delta, "reasoning_content", None)
        piece = delta.content
        if not thought and not piece:
            return

        now = self._clock() - self._start
        if self.first_token is None:
            self.first_token = now
        if thought:
            self.thinking_characters += len(thought)
        if piece:
            if self.first_answer_token is None:
                self.first_answer_token = now
            self.text += piece
            if self._on_text:
                self._on_text(piece)

    def generation(self) -> Generation:
        return Generation(
            text=self.text,
            thinking_characters=self.thinking_characters,
            prompt_tokens=self.prompt_tokens,
            cached_prompt_tokens=self.cached_tokens,
            completion_tokens=self.completion_tokens,
            seconds_to_first_token=self.first_token,
            seconds_to_first_answer_token=self.first_answer_token,
            seconds_total=self._clock() - self._start,
        )


def _request(settings: Settings, messages: list[dict], thinking: str | None) -> dict:
    return {
        "model": settings.ollama.answer_model,
        "messages": messages,
        "stream": True,
        "stream_options": {"include_usage": True},
        "extra_body": {"reasoning_effort": thinking} if thinking else None,
    }


def _stream_chat(
    settings: Settings,
    messages: list[dict],
    thinking: str | None,
    on_text: Callable[[str], None] | None,
    clock: Callable[[], float],
) -> Generation:
    reader = _Reader(on_text, clock)
    with _translate_errors(settings):
        for chunk in _client(settings).chat.completions.create(**_request(settings, messages, thinking)):
            reader.feed(chunk)
    return reader.generation()


async def astream_chat(
    settings: Settings,
    messages: list[dict],
    *,
    thinking: str | None = None,
    on_text: Callable[[str], None] | None = None,
    clock: Callable[[], float] = time.perf_counter,
    trace_name: str = "answer",
) -> Generation:
    """`stream_chat` for the API: the same call and the same numbers, but it can be cancelled (step 17).

    Cancel the asyncio task that awaits it and the connection to Ollama is closed, so the model stops. This works
    at any moment, also during the long wait for the first token. A blocking call in a thread cannot do that:
    closing its client from another thread does not wake the thread that waits for the answer (measured).
    """
    with tracing.span(trace_name, kind="generation", model=settings.ollama.answer_model, input=messages) as step:
        reader = _Reader(on_text, clock)
        async with _async_client(settings) as client:
            with _translate_errors(settings):
                stream = await client.chat.completions.create(**_request(settings, messages, thinking))
                async for chunk in stream:
                    reader.feed(chunk)
        generation = reader.generation()
        _trace_generation(step, generation, thinking)
        return generation


def _async_client(settings: Settings) -> openai.AsyncOpenAI:
    ollama = settings.ollama
    return openai.AsyncOpenAI(base_url=ollama.base_url, api_key="ollama", timeout=ollama.timeout_seconds, max_retries=0)


def _client(settings: Settings, base_url: str | None = None, api_key: str | None = None) -> openai.OpenAI:
    ollama = settings.ollama
    return openai.OpenAI(
        base_url=base_url or ollama.base_url,
        api_key=api_key or "ollama",  # the client needs a key; Ollama ignores it
        timeout=ollama.timeout_seconds,
        max_retries=0,  # a retry would hide a problem and distort the timings
    )


@contextmanager
def _translate_errors(settings: Settings) -> Iterator[None]:
    """Turn the errors of the OpenAI client into an LLMError that says what to do."""
    ollama = settings.ollama
    try:
        yield
    except openai.APIConnectionError as error:
        raise LLMError(
            f"cannot reach Ollama at {ollama.base_url}: {str(error).rstrip('.')}. "
            "Is it running? Open the Ollama app or run: ollama serve"
        ) from error
    except openai.APIStatusError as error:
        message = error.message
        if error.status_code == 404 and "model" in message.lower() and "not found" in message.lower():
            raise LLMError(
                f"the model '{ollama.answer_model}' is not installed in Ollama. "
                f"Get it with: ollama pull {ollama.answer_model}"
            ) from error
        raise LLMError(f"Ollama answered with an error: {message}") from error
    except openai.OpenAIError as error:
        raise LLMError(f"the answer from Ollama was cut short: {error}") from error


def parse_json_object(text: str) -> dict | None:
    """The first JSON object in the text, or None. Models often wrap it in a code block or in words."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def chat_json(
    settings: Settings,
    system: str,
    user: str,
    *,
    thinking: str | None = "none",
    attempts: int = 2,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    trace_name: str = "chat_json",
) -> dict:
    """Ask the model for one JSON object, with no thinking and no randomness.

    Ollama's MLX engine cannot force the shape of an answer (structured output is
    "unavailable"), so the prompt asks for JSON and the reply is parsed here; one
    that is not JSON is asked for again. `model`, `base_url` and `api_key` let the eval's judge be another model,
    or another OpenAI-compatible server; by default it is the answer model on Ollama.
    """
    client = _client(settings, base_url, api_key)
    extra_body = {"reasoning_effort": thinking} if thinking else None
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    with tracing.span(trace_name, kind="generation", model=model or settings.ollama.answer_model, input=messages) as step:
        with _translate_errors(settings):
            for attempt in range(1, attempts + 1):
                response = client.chat.completions.create(
                    model=model or settings.ollama.answer_model,
                    messages=messages,
                    temperature=0,
                    extra_body=extra_body,
                )
                usage = response.usage
                step.usage(
                    prompt_tokens=usage.prompt_tokens if usage else None,
                    completion_tokens=usage.completion_tokens if usage else None,
                )
                content = response.choices[0].message.content or ""
                step.output(content)
                step.metadata(attempt=attempt, reasoning_effort=thinking)
                data = parse_json_object(content)
                if data is not None:
                    return data
        raise LLMError("the model did not answer with a JSON object")


def loaded_model_info(settings: Settings) -> LoadedModel | None:
    """Ask Ollama how much memory the model takes (an Ollama-only call, for diagnostics).

    Returns None when Ollama cannot be asked or the model is not loaded.
    """
    root = settings.ollama.base_url.rstrip("/").removesuffix("/v1")
    wanted = settings.ollama.answer_model
    names = {wanted, wanted if ":" in wanted else f"{wanted}:latest"}
    try:
        with urllib.request.urlopen(f"{root}/api/ps", timeout=DIAGNOSTIC_TIMEOUT_SECONDS) as reply:
            models = json.load(reply).get("models", [])
    except (OSError, ValueError, AttributeError):
        return None

    for model in models:
        if model.get("name") in names or model.get("model") in names:
            if "size" not in model:
                return None
            return LoadedModel(
                size_bytes=model["size"],
                gpu_bytes=model.get("size_vram", 0),
                context_length=model.get("context_length"),
                runner=model.get("runner"),
            )
    return None


def list_models(settings: Settings) -> list[str]:
    """The names of the models installed in Ollama (its own `/api/tags`, for the model picker of story 4.4).

    Raises LLMError when Ollama cannot be reached.
    """
    root = settings.ollama.base_url.rstrip("/").removesuffix("/v1")
    try:
        with urllib.request.urlopen(f"{root}/api/tags", timeout=DIAGNOSTIC_TIMEOUT_SECONDS) as reply:
            models = json.load(reply).get("models", [])
        return sorted(model["name"] for model in models)
    except (OSError, ValueError, AttributeError, KeyError, TypeError) as error:
        raise LLMError(f"cannot list the models of Ollama at {root}: {error}. Is it running? Open the Ollama app or run: ollama serve") from error


def _native_post(settings: Settings, payload: dict) -> dict:
    """POST to Ollama's own `/api/generate` (not the OpenAI API): used only to load and unload a model for the comparison."""
    root = settings.ollama.base_url.rstrip("/").removesuffix("/v1")
    request = urllib.request.Request(
        f"{root}/api/generate", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.ollama.timeout_seconds) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as error:
        raise LLMError(f"Ollama answered {error.code} for the model '{payload['model']}': is it installed? ollama pull {payload['model']}") from error
    except (OSError, ValueError) as error:
        raise LLMError(f"cannot reach Ollama at {root}: {error}. Is it running? Open the Ollama app or run: ollama serve") from error


def load_model(settings: Settings, model: str, clock: Callable[[], float] = time.perf_counter) -> float:
    """Load a model into memory with an empty prompt and return the seconds the request took (a few ms if it was loaded).

    The wall time is used because Ollama leaves `load_duration` out of the reply to an empty prompt.
    """
    started = clock()
    _native_post(settings, {"model": model, "prompt": "", "stream": False})
    return clock() - started


def unload_model(settings: Settings, model: str) -> None:
    """Free the model's memory now (keep it for 0 seconds), so the next model is measured alone."""
    _native_post(settings, {"model": model, "prompt": "", "stream": False, "keep_alive": 0})


def format_stats(model: str, generation: Generation, loaded: LoadedModel | None) -> list[str]:
    """The numbers of one answer, one line each, ready to print."""

    def line(label: str, value: str) -> str:
        return f"{label:<22}{value}"

    def seconds(value: float | None, digits: int = 2) -> str:
        return "unknown" if value is None else f"{value:.{digits}f} s"

    def count(value: int | None) -> str:
        return "unknown" if value is None else f"{value:,} tokens"

    prompt = count(generation.prompt_tokens)
    if generation.cached_prompt_tokens:
        prompt += f" ({generation.cached_prompt_tokens:,} from the cache)"

    lines = [
        line("model", model),
        line("prompt", prompt),
        line("answer", count(generation.completion_tokens)),
        line("time to first token", seconds(generation.seconds_to_first_token)),
    ]
    if generation.thinking_characters:
        first, answer = generation.seconds_to_first_token, generation.seconds_to_first_answer_token
        thinking = "unknown" if first is None or answer is None else seconds(answer - first, 1)
        lines.append(line("thinking", f"{thinking}, about {generation.thinking_characters:,} characters"))
        lines.append(line("time to first answer", seconds(answer)))
    lines.append(line("total time", seconds(generation.seconds_total, 1)))
    speed = generation.tokens_per_second
    lines.append(line("speed", "unknown" if speed is None else f"{speed:.1f} tokens/s"))

    if loaded is None:
        lines.append(line("memory", "unknown (Ollama did not report it)"))
    else:
        parts = [f"{loaded.size_bytes / 1e9:.1f} GB loaded ({loaded.gpu_bytes / 1e9:.1f} GB on the GPU)"]
        if loaded.context_length:
            parts.append(f"context {loaded.context_length:,} tokens")
        if loaded.runner:
            parts.append(f"runner {loaded.runner}")
        lines.append(line("memory", ", ".join(parts)))
    return lines

"""Talking to the language model through the OpenAI-compatible API (ADR 0002, ADR 0013).

Our code only uses `POST /v1/chat/completions`, the standard OpenAI call, so every provider
(`providers.py`) is read the same way. The provider comes from the settings: `[llm] provider` for the
answer, `[llm] keywords_provider` for the keywords. What only some providers can do (the memory a model
takes, loading and unloading it) goes through the provider as an optional capability and answers "unknown"
where it does not exist.
"""

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass

from knowledge_assistant import tracing
from knowledge_assistant.config import Settings
from knowledge_assistant.providers import LLMError, LoadedModel, Provider, custom_provider, get_provider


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
    provider, model = get_provider(settings), settings.llm.answer_model
    with tracing.span(trace_name, kind="generation", model=model, input=messages) as step:
        generation = _stream_chat(provider, model, messages, thinking, on_text, clock)
        _trace_generation(step, generation, thinking, provider)
        return generation


def _trace_generation(step, generation: Generation, thinking: str | None, provider: Provider) -> None:
    step.output(generation.text)
    step.usage(prompt_tokens=generation.prompt_tokens, completion_tokens=generation.completion_tokens)
    step.first_token_after(generation.seconds_to_first_token)
    step.metadata(
        provider=provider.name,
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


def _request(provider: Provider, model: str, messages: list[dict], thinking: str | None) -> dict:
    effort = provider.reasoning_effort(thinking, model)
    return {
        "model": model,
        "messages": messages,
        "stream": True,
        "stream_options": {"include_usage": True},
        "extra_body": {"reasoning_effort": effort} if effort else None,
    }


def _stream_chat(
    provider: Provider,
    model: str,
    messages: list[dict],
    thinking: str | None,
    on_text: Callable[[str], None] | None,
    clock: Callable[[], float],
) -> Generation:
    reader = _Reader(on_text, clock)
    provider.wait_turn()
    with provider.translate_errors(model):
        for chunk in provider.client().chat.completions.create(**_request(provider, model, messages, thinking)):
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
    provider, model = get_provider(settings), settings.llm.answer_model
    with tracing.span(trace_name, kind="generation", model=model, input=messages) as step:
        reader = _Reader(on_text, clock)
        await asyncio.sleep(provider.reserve_wait())
        async with provider.async_client() as client:
            with provider.translate_errors(model):
                stream = await client.chat.completions.create(**_request(provider, model, messages, thinking))
                async for chunk in stream:
                    reader.feed(chunk)
        generation = reader.generation()
        _trace_generation(step, generation, thinking, provider)
        return generation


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
    provider: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    trace_name: str = "chat_json",
) -> dict:
    """Ask the model for one JSON object, with no thinking and no randomness.

    Ollama's MLX engine cannot force the shape of an answer (structured output is
    "unavailable"), so the prompt asks for JSON and the reply is parsed here; one
    that is not JSON is asked for again. `provider` and `model` choose another provider and model (the keywords
    role); `base_url` and `api_key` let the eval's judge be a server that is not a configured provider; by
    default it is the answer model of the default provider.
    """
    if base_url:
        chosen = custom_provider(settings, base_url, api_key)
    else:
        chosen = get_provider(settings, provider)
    model = model or settings.llm.answer_model
    client = chosen.client()
    effort = chosen.reasoning_effort(thinking, model)
    extra_body = {"reasoning_effort": effort} if effort else None
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    with tracing.span(trace_name, kind="generation", model=model, input=messages) as step:
        with chosen.translate_errors(model):
            for attempt in range(1, attempts + 1):
                chosen.wait_turn()
                response = client.chat.completions.create(
                    model=model,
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
                step.metadata(provider=chosen.name, attempt=attempt, reasoning_effort=thinking)
                data = parse_json_object(content)
                if data is not None:
                    return data
        raise LLMError("the model did not answer with a JSON object")


def loaded_model_info(settings: Settings) -> LoadedModel | None:
    """How much memory the answer model takes, if the provider can say (Ollama can); None when it cannot or the model is not loaded."""
    return get_provider(settings).loaded_model_info(settings.llm.answer_model)


def list_models(settings: Settings) -> list[str]:
    """The names of the models the default provider offers (for the model picker of story 4.4).

    Raises LLMError when the provider cannot be reached.
    """
    return get_provider(settings).list_models()


def load_model(settings: Settings, model: str, clock: Callable[[], float] = time.perf_counter) -> float | None:
    """Load a model into memory and return the seconds it took, or None when the provider has no such thing."""
    return get_provider(settings).load_model(model, clock)


def unload_model(settings: Settings, model: str) -> None:
    """Free the model's memory now, so the next model is measured alone; nothing happens for a provider without it."""
    get_provider(settings).unload_model(model)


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
        lines.append(line("memory", "unknown (the provider did not report it)"))
    else:
        parts = [f"{loaded.size_bytes / 1e9:.1f} GB loaded ({loaded.gpu_bytes / 1e9:.1f} GB on the GPU)"]
        if loaded.context_length:
            parts.append(f"context {loaded.context_length:,} tokens")
        if loaded.runner:
            parts.append(f"runner {loaded.runner}")
        lines.append(line("memory", ", ".join(parts)))
    return lines

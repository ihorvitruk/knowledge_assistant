import asyncio

import pytest
from conftest import chat_chunk, usage_chunk

from knowledge_assistant.config import Settings
from knowledge_assistant.llm import (
    Generation,
    LLMError,
    LoadedModel,
    astream_chat,
    chat_json,
    format_stats,
    list_models,
    load_model,
    loaded_model_info,
    stream_chat,
    unload_model,
)

MESSAGES = [{"role": "user", "content": "Say hello."}]


def settings_for(base_url: str, model: str = "test-model") -> Settings:
    return Settings(ollama={"base_url": base_url}, llm={"answer_model": model})


def scripted_clock(*times: float):
    """A clock that returns the given times one by one, so timings are exact."""
    readings = iter(times)
    return lambda: next(readings)


# --- the streamed answer ---------------------------------------------------


def test_the_answer_text_is_assembled_from_the_chunks(fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("Hello"), chat_chunk(" there"), usage_chunk(5, 2)])

    result = stream_chat(
        settings_for(server.base_url), MESSAGES, clock=scripted_clock(0.0, 0.5, 1.0, 2.0)
    )

    assert result.text == "Hello there"


def test_each_piece_of_text_is_passed_on_as_it_arrives(fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("Hello"), chat_chunk(" there"), usage_chunk(5, 2)])
    pieces: list[str] = []

    stream_chat(
        settings_for(server.base_url),
        MESSAGES,
        on_text=pieces.append,
        clock=scripted_clock(0.0, 0.5, 1.0, 2.0),
    )

    assert pieces == ["Hello", " there"]


def test_the_timings_are_measured_from_the_clock(fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("Hello"), chat_chunk(" there"), usage_chunk(5, 3)])

    # readings: start, first chunk, second chunk, end
    result = stream_chat(
        settings_for(server.base_url), MESSAGES, clock=scripted_clock(0.0, 0.5, 1.0, 2.0)
    )

    assert result.seconds_to_first_token == 0.5
    assert result.seconds_to_first_answer_token == 0.5  # no thinking: the same moment
    assert result.seconds_total == 2.0
    # 3 tokens: the first arrived at 0.5 s, the other 2 in the next 1.5 s
    assert result.tokens_per_second == pytest.approx(2 / 1.5)


def test_the_token_counts_come_from_the_usage_chunk(fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("Hi"), usage_chunk(18, 7, cached=11)])

    result = stream_chat(settings_for(server.base_url), MESSAGES, clock=scripted_clock(0, 1, 2))

    assert result.prompt_tokens == 18
    assert result.cached_prompt_tokens == 11
    assert result.completion_tokens == 7


def test_thinking_is_kept_apart_from_the_answer(fake_ollama):
    server = fake_ollama(
        chunks=[
            chat_chunk(reasoning="The user"),
            chat_chunk(reasoning=" wants a greeting."),
            chat_chunk("Hello"),
            usage_chunk(5, 9),
        ]
    )

    # readings: start, three chunks, end
    result = stream_chat(
        settings_for(server.base_url), MESSAGES, clock=scripted_clock(0.0, 1.0, 2.0, 5.0, 6.0)
    )

    assert result.text == "Hello"
    assert result.thinking_characters == len("The user wants a greeting.")
    assert result.seconds_to_first_token == 1.0
    assert result.seconds_to_first_answer_token == 5.0


def test_a_missing_usage_chunk_leaves_the_counts_unknown(fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("Hi")])

    result = stream_chat(settings_for(server.base_url), MESSAGES, clock=scripted_clock(0, 1, 2))

    assert result.completion_tokens is None
    assert result.tokens_per_second is None


# --- the request -----------------------------------------------------------


def test_the_request_asks_for_a_stream_with_usage(fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("Hi"), usage_chunk(1, 1)])

    stream_chat(
        settings_for(server.base_url, model="some-model"),
        MESSAGES,
        clock=scripted_clock(0, 1, 2),
    )

    (body,) = server.requests
    assert body["model"] == "some-model"
    assert body["messages"] == MESSAGES
    assert body["stream"] is True
    assert body["stream_options"] == {"include_usage": True}


def test_without_a_thinking_level_nothing_is_sent_about_it(fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("Hi"), usage_chunk(1, 1)])

    stream_chat(settings_for(server.base_url), MESSAGES, clock=scripted_clock(0, 1, 2))

    assert "reasoning_effort" not in server.requests[0]


def test_a_thinking_level_is_sent_as_reasoning_effort(fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("Hi"), usage_chunk(1, 1)])

    stream_chat(
        settings_for(server.base_url), MESSAGES, thinking="none", clock=scripted_clock(0, 1, 2)
    )

    assert server.requests[0]["reasoning_effort"] == "none"


# --- errors ----------------------------------------------------------------


def test_an_ollama_that_is_not_running_gives_a_clear_error(free_port):
    url = f"http://127.0.0.1:{free_port}/v1"

    with pytest.raises(LLMError) as error:
        stream_chat(settings_for(url), MESSAGES)

    assert url in str(error.value)
    assert "Ollama" in str(error.value)


def test_a_model_that_is_not_installed_tells_how_to_get_it(fake_ollama):
    server = fake_ollama(chat_status=404, chat_error="model 'nope' not found")

    with pytest.raises(LLMError) as error:
        stream_chat(settings_for(server.base_url, model="nope"), MESSAGES)

    assert "ollama pull nope" in str(error.value)


def test_another_server_error_shows_the_servers_message(fake_ollama):
    server = fake_ollama(chat_status=500, chat_error="out of memory")

    with pytest.raises(LLMError) as error:
        stream_chat(settings_for(server.base_url), MESSAGES)

    assert "out of memory" in str(error.value)


# --- the memory diagnostic -------------------------------------------------

LOADED = {
    "name": "test-model",
    "size": 18_492_894_936,
    "size_vram": 18_492_894_936,
    "context_length": 98304,
    "runner": "mlx",
}


def test_the_loaded_model_reports_its_memory(fake_ollama):
    server = fake_ollama(loaded=[LOADED])

    info = loaded_model_info(settings_for(server.base_url))

    assert info == LoadedModel(
        size_bytes=18_492_894_936, gpu_bytes=18_492_894_936, context_length=98304, runner="mlx"
    )


def test_a_model_that_is_not_loaded_gives_no_info(fake_ollama):
    server = fake_ollama(loaded=[{**LOADED, "name": "another-model"}])

    assert loaded_model_info(settings_for(server.base_url)) is None


def test_no_info_when_the_server_cannot_be_asked(free_port):
    assert loaded_model_info(settings_for(f"http://127.0.0.1:{free_port}/v1")) is None


def test_loading_a_model_gives_the_seconds_the_request_took(fake_ollama):
    server = fake_ollama()

    seconds = load_model(settings_for(server.base_url), "other:1b", clock=scripted_clock(10.0, 14.5))

    assert seconds == 4.5
    assert server.requests == [{"model": "other:1b", "prompt": "", "stream": False}]


def test_unloading_a_model_asks_ollama_to_keep_it_for_zero_seconds(fake_ollama):
    server = fake_ollama()

    unload_model(settings_for(server.base_url), "other:1b")

    assert server.requests == [{"model": "other:1b", "prompt": "", "stream": False, "keep_alive": 0}]


def test_loading_without_ollama_says_how_to_start_it(free_port):
    with pytest.raises(LLMError, match="ollama serve"):
        load_model(settings_for(f"http://127.0.0.1:{free_port}/v1"), "other:1b")


# --- the report ------------------------------------------------------------


def test_the_report_lists_the_numbers():
    generation = Generation(
        text="Hello there, how are you?",
        thinking_characters=0,
        prompt_tokens=18,
        cached_prompt_tokens=11,
        completion_tokens=7,
        seconds_to_first_token=0.53,
        seconds_to_first_answer_token=0.53,
        seconds_total=1.2,
    )
    loaded = LoadedModel(
        size_bytes=18_492_894_936, gpu_bytes=18_492_894_936, context_length=98304, runner="mlx"
    )

    report = "\n".join(format_stats("qwen3.8:27b", generation, loaded))

    assert "qwen3.8:27b" in report
    assert "18 tokens (11 from the cache)" in report
    assert "7 tokens" in report
    assert "0.53 s" in report
    assert "tokens/s" in report
    assert "18.5 GB" in report
    assert "98,304" in report
    assert "mlx" in report
    assert "thinking" not in report  # no thinking happened


def test_the_report_shows_how_long_the_thinking_took():
    generation = Generation(
        text="Hello",
        thinking_characters=600,
        prompt_tokens=16,
        cached_prompt_tokens=0,
        completion_tokens=157,
        seconds_to_first_token=0.9,
        seconds_to_first_answer_token=14.9,
        seconds_total=26.5,
    )

    report = "\n".join(format_stats("m", generation, None))

    assert "thinking" in report
    assert "14.0 s" in report  # from the first token to the first answer token


def test_the_report_copes_with_unknown_numbers():
    generation = Generation(text="Hi", seconds_total=1.0)

    report = "\n".join(format_stats("m", generation, None))

    assert "unknown" in report


# --- an answer in JSON ---------------------------------------------------------------


def test_a_json_answer_is_returned_as_a_dictionary(fake_ollama):
    server = fake_ollama(replies=['{"title": "A", "author": null}'])

    assert chat_json(settings_for(server.base_url), "system text", "user text") == {"title": "A", "author": None}


def test_the_json_may_be_wrapped_in_a_code_block_or_in_words(fake_ollama):
    server = fake_ollama(replies=['Here it is:\n```json\n{"title": "A"}\n```\nHope that helps.'])

    assert chat_json(settings_for(server.base_url), "s", "u") == {"title": "A"}


def test_an_answer_that_is_not_json_is_asked_for_again(fake_ollama):
    server = fake_ollama(replies=["I cannot say.", '{"title": "A"}'])

    assert chat_json(settings_for(server.base_url), "s", "u") == {"title": "A"}
    assert len(server.requests) == 2


def test_an_answer_that_is_never_json_is_an_error(fake_ollama):
    server = fake_ollama(replies=["I cannot say."])

    with pytest.raises(LLMError, match="JSON"):
        chat_json(settings_for(server.base_url), "s", "u")


def test_the_request_is_plain_exact_and_without_thinking(fake_ollama):
    server = fake_ollama(replies=["{}"])

    chat_json(settings_for(server.base_url), "the rules", "the pages")

    (body,) = server.requests
    assert body["messages"] == [
        {"role": "system", "content": "the rules"},
        {"role": "user", "content": "the pages"},
    ]
    assert body["temperature"] == 0 and body["reasoning_effort"] == "none"
    assert not body.get("stream")


def test_a_json_chat_with_ollama_not_running_gives_a_clear_error(free_port):
    with pytest.raises(LLMError, match="Ollama"):
        chat_json(settings_for(f"http://127.0.0.1:{free_port}/v1"), "s", "u")


# --- the cancellable stream of the API (step 17) -------------------------------


def test_the_async_stream_gives_the_same_answer_and_numbers_as_the_blocking_one(fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("", "hmm"), chat_chunk("Hello"), chat_chunk(" there"), usage_chunk(5, 2, cached=3)])
    settings = settings_for(server.base_url)
    pieces: list[str] = []

    blocking = stream_chat(settings, MESSAGES, clock=scripted_clock(0.0, 0.5, 1.0, 1.5, 2.0))
    streamed = asyncio.run(astream_chat(settings, MESSAGES, on_text=pieces.append, clock=scripted_clock(0.0, 0.5, 1.0, 1.5, 2.0)))

    assert streamed == blocking
    assert pieces == ["Hello", " there"]
    assert (streamed.text, streamed.prompt_tokens, streamed.cached_prompt_tokens, streamed.thinking_characters) == ("Hello there", 5, 3, 3)


def test_the_async_stream_passes_the_thinking_level_on(fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("Hi"), usage_chunk(5, 1)])

    asyncio.run(astream_chat(settings_for(server.base_url), MESSAGES, thinking="none"))

    assert server.requests[-1]["reasoning_effort"] == "none"


def test_the_async_stream_says_what_to_do_when_ollama_is_not_running(free_port):
    with pytest.raises(LLMError, match="ollama serve"):
        asyncio.run(astream_chat(settings_for(f"http://127.0.0.1:{free_port}/v1"), MESSAGES))


def test_the_installed_models_are_listed_by_name(fake_ollama):
    server = fake_ollama(installed=["b:1", "a:2"])

    assert list_models(settings_for(server.base_url)) == ["a:2", "b:1"]


def test_listing_the_models_says_what_to_do_when_ollama_is_not_running(free_port):
    with pytest.raises(LLMError, match="ollama serve"):
        list_models(settings_for(f"http://127.0.0.1:{free_port}/v1"))

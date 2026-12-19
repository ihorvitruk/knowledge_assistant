"""The Gemini provider (ADR 0013, step 24, story 9.2): the key, the model list, the errors, the saved provider.

No test touches the network: a local fake server stands for Google, and the key is a made-up string.
"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from conftest import chat_chunk, usage_chunk
from knowledge_assistant.config import GEMINI_BASE_URL, PROVIDERS, Settings
from knowledge_assistant.llm import LLMError, chat_json, stream_chat
from knowledge_assistant.providers import GeminiProvider, QuotaError, get_provider

KEY = "AIza-test-key-0123456789"


def gemini_settings(base_url: str = GEMINI_BASE_URL, **gemini) -> Settings:
    return Settings(llm={"provider": "gemini", "answer_model": "gemini-test-flash"}, gemini={"base_url": base_url, "api_key": KEY, **gemini})


def models_body(*ids: str) -> str:
    return json.dumps({"object": "list", "data": [{"id": name, "object": "model", "owned_by": "google"} for name in ids]})


# --- the settings and the key -------------------------------------------------


def test_gemini_is_a_known_provider_and_online():
    provider = get_provider(gemini_settings())

    assert "gemini" in PROVIDERS
    assert isinstance(provider, GeminiProvider)
    assert (provider.name, provider.online, provider.can_load_models) == ("gemini", True, False)
    assert provider.base_url == GEMINI_BASE_URL


def test_without_a_key_the_error_says_where_to_put_it():
    settings = Settings(llm={"provider": "gemini", "answer_model": "gemini-test-flash"})

    with pytest.raises(LLMError, match=r"secrets\.toml.*KA_GEMINI__API_KEY"):
        get_provider(settings)


def test_the_key_is_read_from_secrets_toml(tmp_path: Path):
    (tmp_path / "secrets.toml").write_text(f'[gemini]\napi_key = "{KEY}"\n')

    assert get_provider(Settings(), "gemini").api_key == KEY


def test_an_environment_variable_wins_over_secrets_toml(tmp_path: Path, monkeypatch):
    (tmp_path / "secrets.toml").write_text('[gemini]\napi_key = "from-the-file"\n')
    monkeypatch.setenv("KA_GEMINI__API_KEY", KEY)

    assert get_provider(Settings(), "gemini").api_key == KEY


def test_the_key_is_not_in_any_printed_form():
    settings = gemini_settings()
    provider = get_provider(settings)

    for shown in (repr(settings), str(settings), repr(settings.gemini), repr(provider), str(provider), json.dumps(settings.model_dump(mode="json"))):
        assert KEY not in shown


def test_the_example_file_shows_where_the_key_goes():
    example = (Path(__file__).parent.parent / "secrets.example.toml").read_text()

    assert "[gemini]" in example and "api_key" in example and KEY not in example


def test_git_ignores_the_secrets_file():
    ignore = (Path(__file__).parent.parent / ".gitignore").read_text().splitlines()

    assert "secrets.toml" in ignore


# --- the chat call -------------------------------------------------------------


def test_the_key_is_sent_as_a_bearer_token_and_the_answer_streams(fake_ollama):
    fake = fake_ollama(chunks=[chat_chunk("Hello"), usage_chunk(12, 3)])
    settings = gemini_settings(fake.base_url)

    generation = stream_chat(settings, [{"role": "user", "content": "hi"}])

    assert generation.text == "Hello"
    assert (generation.prompt_tokens, generation.completion_tokens) == (12, 3)
    assert fake.auth_headers == [f"Bearer {KEY}"]
    assert fake.requests[0]["model"] == "gemini-test-flash"


def test_the_keywords_json_works_on_gemini(fake_ollama):
    fake = fake_ollama(replies=['```json\n{"keywords": "boiling point"}\n```'])
    settings = gemini_settings(fake.base_url)

    assert chat_json(settings, "rules", "question") == {"keywords": "boiling point"}


def test_gemini_cannot_switch_thinking_off_so_none_becomes_the_lowest_level(fake_ollama):
    fake = fake_ollama(chunks=[chat_chunk("x"), usage_chunk(1, 1)], replies=['{"a": 1}'])
    settings = gemini_settings(fake.base_url)

    chat_json(settings, "s", "u", thinking="none")
    stream_chat(settings, [{"role": "user", "content": "hi"}], thinking="none")
    stream_chat(settings, [{"role": "user", "content": "hi"}], thinking="high")

    assert [request["reasoning_effort"] for request in fake.requests] == ["low", "low", "high"]


# --- the errors in plain words ---------------------------------------------------


@pytest.mark.parametrize("status", [400, 401, 403])
def test_a_wrong_key_says_so_and_where_to_fix_it(fake_ollama, status):
    fake = fake_ollama(chat_status=status, chat_error=f"API key not valid. Please pass a valid API key. {KEY}")

    with pytest.raises(LLMError) as raised:
        stream_chat(gemini_settings(fake.base_url), [{"role": "user", "content": "hi"}])

    assert "key" in str(raised.value) and "secrets.toml" in str(raised.value)
    assert KEY not in str(raised.value)


def test_a_used_up_quota_or_rate_limit_is_explained_and_not_retried(fake_ollama):
    fake = fake_ollama(chat_status=429, chat_error="Resource has been exhausted (e.g. check quota).")

    with pytest.raises(LLMError) as raised:
        stream_chat(gemini_settings(fake.base_url), [{"role": "user", "content": "hi"}])

    message = str(raised.value)
    assert "rate limit" in message and "quota" in message and "not retried" in message
    assert len(fake.requests) == 1  # no silent retry


def test_a_model_with_no_free_quota_at_all_says_so_instead_of_asking_to_wait(fake_ollama):
    """`limit: 0` in Google's 429 is not a burst: this model has no free tier, and waiting will not help."""
    detail = "Quota exceeded for metric: generate_content_free_tier_input_token_count, limit: 0, model: gemini-test-flash"
    fake = fake_ollama(chat_status=429, chat_body=json.dumps([{"error": {"code": 429, "message": detail}}]))

    with pytest.raises(LLMError) as raised:
        stream_chat(gemini_settings(fake.base_url), [{"role": "user", "content": "hi"}])

    message = str(raised.value)
    assert "no free quota" in message and "Waiting will not help" in message and "gemini-test-flash" in message
    assert len(fake.requests) == 1


def test_google_errors_come_as_a_list_and_the_overload_is_explained_and_not_retried(fake_ollama):
    body = json.dumps([{"error": {"code": 503, "message": "This model is currently experiencing high demand.", "status": "UNAVAILABLE"}}])
    fake = fake_ollama(chat_status=503, chat_body=body)

    with pytest.raises(LLMError) as raised:
        stream_chat(gemini_settings(fake.base_url), [{"role": "user", "content": "hi"}])

    assert "high demand" in str(raised.value) and "not retried" in str(raised.value) and "Google's side" in str(raised.value)
    assert len(fake.requests) == 1


def test_an_unknown_model_names_the_model_list(fake_ollama):
    fake = fake_ollama(chat_status=404, chat_error="models/nope is not found for API version v1beta")
    settings = Settings(llm={"provider": "gemini", "answer_model": "nope"}, gemini={"base_url": fake.base_url, "api_key": KEY})

    with pytest.raises(LLMError, match="nope"):
        stream_chat(settings, [{"role": "user", "content": "hi"}])


def test_an_unreachable_google_says_so(free_port):
    settings = gemini_settings(f"http://127.0.0.1:{free_port}/v1beta/openai/")

    with pytest.raises(LLMError, match="cannot reach Google AI Studio"):
        stream_chat(settings, [{"role": "user", "content": "hi"}])


# --- the model list ---------------------------------------------------------------


def test_the_model_list_keeps_only_text_models(serve):
    url = serve(
        {
            "/v1beta/openai/models": (
                200,
                models_body(
                    "models/gemini-3.8-flash",
                    "gemini-3.6-flash",
                    "gemma-4-27b",
                    "gemini-embedding-001",
                    "gemini-3.1-flash-image",
                    "gemini-nano-banana-3",
                    "gemini-3.8-flash-tts",
                    "gemini-transcribe-1",
                    "gemini-live-1",
                    "gemini-omni-1.2-flash",
                    "imagen-4",
                    "veo-3",
                    "gemini-2.5-computer-use-preview-10-2025",
                    "gemini-robotics-er-2-preview",
                ),
            )
        }
    )

    names = get_provider(gemini_settings(f"{url}/v1beta/openai/")).list_models()

    assert names == ["gemini-3.6-flash", "gemini-3.8-flash", "gemma-4-27b"]


def test_the_model_list_is_kept_for_a_while(serve, tmp_path: Path):
    routes = {"/v1beta/openai/models": (200, models_body("gemini-3.8-flash"))}
    url = serve(routes)
    cache = tmp_path / "models.json"
    provider = get_provider(gemini_settings(f"{url}/v1beta/openai/", models_cache=cache))
    assert provider.list_models() == ["gemini-3.8-flash"]
    assert cache.is_file() and KEY not in cache.read_text()

    # Google now fails, but the list is still fresh: it comes from the file.
    routes["/v1beta/openai/models"] = (500, "{}")
    assert provider.list_models() == ["gemini-3.8-flash"]


def test_an_old_list_is_asked_for_again(serve, free_port, tmp_path: Path):
    url = serve({"/v1beta/openai/models": (200, models_body("gemini-3.8-flash"))})
    cache = tmp_path / "models.json"
    get_provider(gemini_settings(f"{url}/v1beta/openai/", models_cache=cache)).list_models()

    stale = Settings(
        gemini={"base_url": f"http://127.0.0.1:{free_port}/v1beta/openai/", "api_key": KEY, "models_cache": cache, "models_cache_hours": 0},
    )
    with pytest.raises(LLMError, match="cannot reach Google AI Studio"):
        get_provider(stale, "gemini").list_models()


def test_a_list_cached_for_another_address_is_not_used(serve, tmp_path: Path):
    url = serve({"/v1beta/openai/models": (200, models_body("gemini-3.8-flash"))})
    cache = tmp_path / "models.json"
    get_provider(gemini_settings(f"{url}/v1beta/openai/", models_cache=cache)).list_models()
    other = serve({"/v1beta/openai/models": (200, models_body("gemini-3.6-flash"))})

    assert get_provider(gemini_settings(f"{other}/v1beta/openai/", models_cache=cache)).list_models() == ["gemini-3.6-flash"]


def test_a_broken_cache_file_is_ignored(serve, tmp_path: Path):
    url = serve({"/v1beta/openai/models": (200, models_body("gemini-3.8-flash"))})
    cache = tmp_path / "models.json"
    cache.write_text("not json {")

    assert get_provider(gemini_settings(f"{url}/v1beta/openai/", models_cache=cache)).list_models() == ["gemini-3.8-flash"]


def test_a_rejected_key_in_the_list_call_is_explained(serve, tmp_path: Path):
    url = serve({"/v1beta/openai/models": (403, json.dumps({"error": {"message": "API key not valid", "code": 403}}))})

    with pytest.raises(LLMError, match="secrets.toml"):
        get_provider(gemini_settings(f"{url}/v1beta/openai/", models_cache=tmp_path / "m.json")).list_models()


# --- the saved answer names the provider -------------------------------------------


def test_the_saved_answer_names_the_provider():
    from knowledge_assistant.chats.record import answer_details_without_search
    from knowledge_assistant.llm import Generation

    details = answer_details_without_search("gemini", "gemini-3.8-flash", Generation(text="x"))

    assert (details.model, details.details["provider"]) == ("gemini-3.8-flash", "gemini")


# --- step 26: pacing, Gemma, the quota error --------------------------------------


def test_gemma_does_not_accept_a_thinking_level_so_none_is_sent(fake_ollama):
    """Found in step 26: Gemma through the compatible endpoint answers 400 "Thinking level is not supported"."""
    fake = fake_ollama(chunks=[chat_chunk("x"), usage_chunk(1, 1)], replies=['{"a": 1}'])
    settings = Settings(llm={"provider": "gemini", "answer_model": "gemma-4-31b-it"}, gemini={"base_url": fake.base_url, "api_key": KEY})

    chat_json(settings, "s", "u", thinking="none")
    stream_chat(settings, [{"role": "user", "content": "hi"}], thinking="high")

    assert all("reasoning_effort" not in request for request in fake.requests)


def test_requests_are_paced_by_the_minimum_gap_of_the_provider():
    provider = get_provider(gemini_settings(min_seconds_between_requests=6.0))

    waits = [provider.reserve_wait(clock=lambda t=t: t) for t in (100.0, 101.0, 101.5, 120.0)]

    assert waits == [0.0, 5.0, 10.5, 0.0]  # the next request is booked 6 s after the one before it, even when asked together


def test_without_a_gap_there_is_no_wait():
    assert [get_provider(gemini_settings()).reserve_wait(clock=lambda: 5.0) for _ in range(3)] == [0.0, 0.0, 0.0]


def test_a_paced_call_waits_before_it_is_sent(fake_ollama, monkeypatch):
    fake = fake_ollama(chunks=[chat_chunk("x"), usage_chunk(1, 1)], replies=['{"a": 1}'])
    slept: list[float] = []
    monkeypatch.setattr("knowledge_assistant.providers.time.sleep", slept.append)
    settings = gemini_settings(fake.base_url, min_seconds_between_requests=4.0)

    stream_chat(settings, [{"role": "user", "content": "hi"}])
    chat_json(settings, "s", "u")

    assert len(fake.requests) == 2 and len(slept) == 1 and 0 < slept[0] <= 4.0


def test_a_rate_limit_is_a_quota_error_so_a_run_can_tell_it_from_another_failure(fake_ollama):
    fake = fake_ollama(chat_status=429, chat_error="Resource has been exhausted (e.g. check quota).")

    with pytest.raises(QuotaError):
        stream_chat(gemini_settings(fake.base_url), [{"role": "user", "content": "hi"}])


def test_an_overload_is_not_a_quota_error(fake_ollama):
    fake = fake_ollama(chat_status=503, chat_error="high demand")

    with pytest.raises(LLMError) as raised:
        stream_chat(gemini_settings(fake.base_url), [{"role": "user", "content": "hi"}])

    assert not isinstance(raised.value, QuotaError)

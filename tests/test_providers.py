"""The provider layer (ADR 0013, step 23): the default provider, its optional capabilities, and the settings that choose it."""

import pytest
from pydantic import ValidationError

from conftest import chat_chunk, usage_chunk
from knowledge_assistant.config import Settings
from knowledge_assistant.llm import LLMError, chat_json, format_stats, loaded_model_info, stream_chat
from knowledge_assistant.providers import OllamaProvider, Provider, custom_provider, get_provider


def settings_for(base_url: str, **llm) -> Settings:
    return Settings(ollama={"base_url": base_url}, llm=llm)


# --- the settings choose the provider ----------------------------------------


def test_the_default_provider_is_ollama_at_the_configured_address():
    provider = get_provider(Settings())

    assert isinstance(provider, OllamaProvider)
    assert provider.name == "ollama"
    assert provider.base_url == "http://localhost:11434/v1"
    assert provider.online is False


def test_an_unknown_provider_in_the_config_is_an_error_naming_the_known_ones():
    with pytest.raises(ValidationError, match="unknown provider 'nowhere'.*ollama"):
        Settings(llm={"provider": "nowhere"})


def test_an_unknown_provider_asked_for_by_name_says_which_exist():
    with pytest.raises(LLMError, match="unknown provider 'nowhere'.*ollama"):
        get_provider(Settings(), "nowhere")


def test_the_keywords_follow_the_answer_unless_they_are_set():
    follows = Settings(llm={"answer_model": "big:27b"}).llm
    own = Settings(llm={"answer_model": "big:27b", "keywords_model": "small:4b"}).llm

    assert (follows.keywords_provider_name, follows.keywords_model_name) == ("ollama", "big:27b")
    assert (own.keywords_provider_name, own.keywords_model_name) == ("ollama", "small:4b")


def test_a_models_setting_left_in_the_ollama_section_says_where_it_moved():
    with pytest.raises(ValidationError, match=r"answer_model moved to the \[llm\] section"):
        Settings(ollama={"answer_model": "x"})
    with pytest.raises(ValidationError, match=r"keywords_model moved to the \[llm\] section"):
        Settings(ollama={"keywords_model": "x"})


# --- optional capabilities ----------------------------------------------------


def test_ollama_can_load_models_and_a_plain_provider_cannot():
    plain = custom_provider(Settings(), "http://example.invalid/v1")

    assert get_provider(Settings()).can_load_models is True
    assert plain.can_load_models is False


def test_a_provider_without_the_capabilities_answers_unknown_and_never_raises():
    plain = custom_provider(Settings(), "http://example.invalid/v1")

    assert plain.loaded_model_info("any") is None
    assert plain.load_model("any", clock=lambda: 0.0) is None
    assert plain.unload_model("any") is None


def test_the_report_says_the_provider_did_not_report_memory_when_it_cannot():
    from knowledge_assistant.llm import Generation

    lines = format_stats("m", Generation(text="x", seconds_total=1.0), None)

    assert any("memory" in line and "unknown (the provider did not report it)" in line for line in lines)


# --- the model list ---------------------------------------------------------


def test_ollama_lists_its_installed_models_with_its_own_call(fake_ollama):
    server = fake_ollama(installed=["b:1", "a:2"])

    assert get_provider(settings_for(server.base_url)).list_models() == ["a:2", "b:1"]


def test_any_provider_lists_its_models_with_the_standard_call(fake_ollama):
    server = fake_ollama(installed=["gem-b", "gem-a"])
    plain = custom_provider(Settings(), server.base_url)

    assert plain.list_models() == ["gem-a", "gem-b"]


def test_a_provider_that_cannot_be_reached_says_which_one_and_what_to_do(free_port):
    plain = custom_provider(Settings(), f"http://127.0.0.1:{free_port}/v1")

    with pytest.raises(LLMError, match="cannot reach the judge's server"):
        plain.list_models()


# --- the calls go to the chosen provider --------------------------------------


def test_the_answer_goes_to_the_default_provider_and_model(fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("Hi"), usage_chunk(3, 1)])

    result = stream_chat(settings_for(server.base_url, answer_model="the-model"), [{"role": "user", "content": "x"}])

    assert result.text == "Hi"
    assert server.requests[-1]["model"] == "the-model"


def test_chat_json_can_name_the_provider_and_the_model(fake_ollama):
    server = fake_ollama(replies=['{"a": 1}'])

    data = chat_json(settings_for(server.base_url), "s", "u", provider="ollama", model="small:4b")

    assert data == {"a": 1}
    assert server.requests[-1]["model"] == "small:4b"


def test_chat_json_with_a_base_url_uses_that_server_not_the_provider(fake_ollama, free_port):
    server = fake_ollama(replies=['{"a": 1}'])
    settings = settings_for(f"http://127.0.0.1:{free_port}/v1")  # the provider is down; the judge's server is up

    assert chat_json(settings, "s", "u", model="judge", base_url=server.base_url) == {"a": 1}


def test_the_trace_of_a_call_names_the_provider(fake_ollama, monkeypatch):
    from contextlib import contextmanager

    from knowledge_assistant import tracing

    class Recorder:
        def __init__(self):
            self.metadata_seen: dict = {}

        def metadata(self, **fields):
            self.metadata_seen.update(fields)

        def output(self, *args, **kwargs): ...
        def usage(self, *args, **kwargs): ...
        def first_token_after(self, *args, **kwargs): ...

    recorder = Recorder()

    @contextmanager
    def fake_span(*args, **kwargs):
        yield recorder

    server = fake_ollama(chunks=[chat_chunk("Hi"), usage_chunk(3, 1)])
    monkeypatch.setattr(tracing, "span", fake_span)

    stream_chat(settings_for(server.base_url), [{"role": "user", "content": "x"}])

    assert recorder.metadata_seen["provider"] == "ollama"

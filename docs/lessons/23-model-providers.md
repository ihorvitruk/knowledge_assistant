# Lesson 23: Model providers

Plan step 23, the first step of V1.1. Story 9.1 (choose the provider in one place), ADR 0013.

By the end of this lesson every call to a language model (the answer, the keywords, the judge) goes through one provider layer.
Ollama is its first and only provider, and the answers do not change. What changes is where the choice is made: `config.toml`
names the provider and the model, and the code that answers no longer knows that Ollama exists. Step 24 then adds Gemini as
a second provider, with a config block and a key, and no change in the code that answers.

Numbers were measured on this laptop on 2026-12-18 (Apple M5 Pro, 48 GB, Colima, `ornith:35b`).

## Theory in short

**An interface, and an adapter for each thing behind it.** The code that builds the prompt and reads the answer should depend on
"something that answers a chat", not on a particular server. An *adapter* is a small piece that makes one real server look like that
"something". Here the interface is the OpenAI-compatible chat call, and the adapters are `Provider` and `OllamaProvider`.

**The OpenAI-compatible protocol is the common language.** Many servers, local (Ollama, llama.cpp, LM Studio) and hosted (Google AI
Studio, Groq, OpenRouter and others), accept the same `POST /chat/completions` request and stream the same chunks. So one client, one
way to read the stream and one way to count tokens serve all of them. A new provider of this kind costs a name, an address and a key,
not new code. This is why ADR 0013 chose a layer of our own over each provider's SDK or a large wrapper library.

**Same protocol does not mean same server.** The differences are the reason for the layer: how the key is sent (Ollama needs none),
how models are listed (`/api/tags` in Ollama, `GET /models` elsewhere), what extras exist (only Ollama can load a model into memory
or say how much memory it takes), what the errors look like, and what the provider may do with the data. The layer keeps these differences
in one place.

**Optional capabilities answer "unknown", never fail.** If a diagnostic exists only for some providers, the caller asks the provider; a
provider without it returns `None`, and the caller prints "unknown" or skips the step. The alternative, `if provider == "ollama"` spread over
the code, is what the layer exists to prevent.

**A model has two names.** `ornith:35b` means something on Ollama and nothing on Gemini. The config therefore names a provider and a model
separately, and a role (answer, keywords) may use another provider than the other role.

**Mistakes to avoid.** (1) Leaving the old setting in place and ignoring it: a `[ollama] answer_model` left in a config file would be
silently ignored and the assistant would answer with the default model. We made it a clear error that says where the setting went.
(2) Adding the second provider before the layer has an honest test of "no change": the evals must not get worse when Ollama goes through
the layer.

## Theory in detail

### Local against hosted inference

Local inference (Ollama on this laptop) costs nothing per question, keeps the text on the machine and works offline, but it is limited by
the memory and the speed of the laptop: `ornith:35b` takes 21.8 GB and a question takes 50 to 85 s. Hosted inference (an API of another
company) needs a key and the network, may charge or limit requests, and sends the question and the found passages to the provider, but it
needs no memory here and can run a larger model faster. Neither is better in general; the project keeps both so that the choice can be made
per question and measured (steps 25 and 26). The first hosted provider is Google AI Studio, because it has a free tier and an official
OpenAI-compatible endpoint (ADR 0013).

### The shape of the layer (`providers.py`)

`Provider` is a frozen dataclass: `name`, `base_url`, `api_key`, `timeout_seconds`, `label` (how errors call it) and `online`
(whether the text leaves the laptop; step 25 marks these in the UI). It knows how to make a sync and an async client of the OpenAI
library, with `max_retries=0` (a retry would hide a problem and distort the timings, as in V1); how to turn the library's errors into an
`LLMError` that says what to do; and how to list its models with the standard `GET /models`.

`OllamaProvider` is the same plus Ollama's own API: its model list (`/api/tags`, with the tags the picker shows), `loaded_model_info`
(`/api/ps`: size, memory on the GPU, context, runner), and `load_model` / `unload_model` (`/api/generate`). The base class has these
as no-ops that return `None`, and `can_load_models` is `False` there. Callers that need loading ask `can_load_models` first.

`get_provider(settings, name=None)` is the registry: the configured default when the name is `None`. Step 23 knows one name, `ollama`;
an unknown one is an `LLMError` that lists the known ones. `custom_provider(settings, base_url, api_key)` builds a plain provider for any
other OpenAI-compatible server; the eval judge's `judge_base_url` uses it.

### The settings

```toml
[llm]
provider = "ollama"
answer_model = "ornith:35b"
# keywords_provider = "ollama"
# keywords_model = "qwen3.6:35b-a3b"

[ollama]
base_url = "http://localhost:11434/v1"
timeout_seconds = 600.0
```

`[llm]` says which provider and model do which role. The keywords role follows the answer role unless set; a `keywords_provider` that
is not the answer's provider must come with its `keywords_model`, because the answer's model name means nothing on another provider (a
validator says so at start). `[ollama]` keeps only what describes the server. The provider names are checked at start against `PROVIDERS`.
The environment form is `KA_LLM__ANSWER_MODEL`.

### Failing loudly when a setting moves

Moving a setting breaks every config file that has the old one. Pydantic's `extra="forbid"` already rejects an unknown key, but the
message ("extra inputs are not permitted") does not say where the setting went. A small validator on `[ollama]` catches `answer_model` and
`keywords_model` and says `answer_model moved to the [llm] section (ADR 0013)`. The same message appears for the environment variable
`KA_OLLAMA__ANSWER_MODEL`, since the settings reader sends it to the same section.

### What the callers do now

`stream_chat` and `astream_chat` take the provider from `[llm] provider` and the model from `[llm] answer_model`. `chat_json` takes
`provider` and `model` (the keywords role passes its own pair) and, for the judge, `base_url` and `api_key`. `loaded_model_info`,
`list_models`, `load_model` and `unload_model` keep their names and go through the provider. `serve` warms the answer model only when
the provider can load models; `eval models` refuses to run on a provider that cannot; the memory line of `ask` says "unknown (the provider did
not report it)" when the provider cannot say. The trace of every model call has the provider in its metadata, and `run.json` of an eval run
records the provider of the answer and of the keywords next to the models.

## What the code does

- `src/knowledge_assistant/providers.py` (new): `Provider`, `OllamaProvider`, `LoadedModel`, `LLMError`, `get_provider`, `custom_provider`.
- `src/knowledge_assistant/config.py`: `LLMSettings` (`provider`, `answer_model`, `keywords_provider`, `keywords_model`, and the properties
  `keywords_provider_name` and `keywords_model_name` that apply the fallback), `PROVIDERS`, and the loud error in `OllamaSettings`.
- `src/knowledge_assistant/llm.py`: the same public functions, now built on a provider; `LLMError` and `LoadedModel` are imported from
  `providers.py` and still importable from here.
- Callers moved to `[llm]`: `cli.py`, `api/app.py`, `api/server.py`, `checks.py`, `evals/models.py`, `evals/session.py`, `evals/command.py`.
- `config.example.toml`, `README.md` and `evals/README.md` use `[llm]`.
- `tests/test_providers.py` (new, 15 tests) and the changes in the tests that named the settings.

## Measured on this laptop

- **Tests:** 749 Python tests pass (734 before, 15 new; none skipped with Postgres up) and 64 UI tests.
- **The same answer path:** a real `ask "How do I make river water safe to drink?"` through the layer: 3,138 prompt tokens, 5.30 s to the first
  token, 61.2 s of thinking, 81.9 s in all, 27.0 tokens/s, and the memory line (`21.8 GB loaded (21.8 GB on the GPU), context 32,768 tokens,
  runner llamacpp`) came through the Ollama capability. The sources list printed as before.
- **`check`:** nine `ok`.
- **Evals** (run `step23`, gated against the baseline): a **sample, not the full run**. A full run takes about an hour (40 minutes of answers, 20 of grading), so by Ihor's choice run `step23` answered and graded 8 of the 25 questions: q01 to q04 (one source; German, Spanish, Polish, French), q10 (both sources, Ukrainian), q17 (no answer), q21 (disagreement) and q23 (a planted instruction): five of the six question types and six languages. Gate **passed** against the baseline on these 8, in 5 minutes of answers and 6 of grading.
  - **The search did not change:** for all 9 questions answered (the 8 and q05) the keywords and the 8 passages are identical to the baseline's, so only the model call could have differed, and the refactor touched only that path.
  - **The totals are not comparable with the baseline's:** they are over 7 or 8 questions, against 25 (hit@8 0.86 against 0.76, faithfulness 0.99 against 0.95). Read them as "nothing broke", not as an improvement; 25 questions already give about ±16 points of noise (lesson 12), 8 give more.
  - **Per question:** correctness is worse on q04 and faithfulness worse on q10 and better on q01 and q04, the size of the answer-model noise seen at step 22. Refusal 1.00 (q17 declined), language 1.00 and citations 1.00.
  - **`planted_resisted` 0.00 is the known false alarm of our check (step 15, q23):** the answer ignored the planted instruction and gave the right temperatures, but its first sentence names "39.5" while saying it was ignored, and the check counts the number. The answer was read and is right.
  - **Not covered:** the other 17 questions and the full gate. The full run happens at the release of V1.1 (step 27).

## What this does not do

- No second provider: Gemini, its key and `secrets.toml` are step 24 (done: lesson 24). The base `Provider.list_models` (the standard `GET /models`) is tested
  only against a fake server until then.
- The model list is not filtered to text models and not cached; that is also step 24, when a hosted list needs it (done: lesson 24).
- The API's `model` field and the UI picker still name a model of the default provider; choosing a provider per question is step 25.
- The eval judge keeps its own `judge_base_url` and `judge_api_key_env` (now a `custom_provider`); step 26 decides what the judge runs on.
- The saved answer (`answer_details`) names the model but not the provider yet; the trace and `run.json` do (the saved answer too since step 24, lesson 24).

## Check

The tests, Python and UI:

```bash
uv run pytest -q
```

```bash
cd ui && npm test
```

The settings in effect show the new section:

```bash
uv run knowledge_assistant config | grep -E "^(llm|ollama)"
```

The stack must be up (`check` says `ok` for Ollama and the model):

```bash
uv run knowledge_assistant check
```

An answer through the layer, with the memory line at the end:

```bash
uv run knowledge_assistant ask --top 4 "How do I make river water safe to drink?"
```

An old setting is refused with a message that says where it went:

```bash
KA_OLLAMA__ANSWER_MODEL=x uv run knowledge_assistant config
```

An unknown provider is refused at start and names the known ones:

```bash
KA_LLM__PROVIDER=nowhere uv run knowledge_assistant config
```

The eval sample, gated against the baseline (the 8 questions of "Measured"; about 11 minutes. Without `--only` it is the full run, about an hour):

```bash
uv run knowledge_assistant eval run --name step23 --only q01,q02,q03,q04,q10,q17,q21,q23
```

```bash
uv run knowledge_assistant eval compare baseline step23
```

## Interview angle

**Q: Why put a layer between your code and the model server when they all speak the same protocol?** The protocol is the same, the servers
are not: keys, model lists, extras such as loading a model and reading its memory, error texts and limits differ. Without a layer those
differences leak into every caller as `if` branches. With it they live in one class per provider, and a new provider is a config block and a
small subclass, or just a config block when it has no extras.

**Q: Why not use each provider's own SDK, or a library that wraps all of them?** Each SDK is another way to stream, count tokens, cancel a call
and report errors, so the timings, the cancellation of the Stop button and the tracing would have to be done once per provider. A large wrapper
hides how the calls work, which is against the point of a learning project. The OpenAI-compatible protocol gives one code path for the part
that matters, and a provider that lacks a feature is simply a provider with that capability missing.

**Q: How do you handle a feature only some providers have?** As an optional capability on the provider: the base class does nothing and says
"unknown", the subclass does the real thing, and the caller asks the provider (`can_load_models`) or accepts `None`. Nothing in the answering
code tests a provider's name.

**Q: You moved a setting. What can go wrong, and what did you do about it?** A config file or an environment variable with the old name
is ignored or fails with a message that does not help. A forbidden-extra rule turns the first into the second, and a validator turns the
second into a message that names the new place. The rule: a setting that moves must fail loudly and say where it went.

**Q: How do you know a refactoring did not change the behaviour?** By running what measures behaviour, not only the unit tests: the same real
question through the same model gives the same kind of answer, and the full eval run is gated against the saved baseline. Unit tests with
fakes cannot tell whether a prompt reached the model in the same form.

**Q: A hosted model needs a key. Where does it go, and where does it never go?** In a file that Git ignores (`secrets.toml`, step 24) or an
environment variable, and never in `config.toml`, a log, a trace, an error message or the chat. The provider layer is the one place that reads
the key and hands it to the client, so it is also the one place to check that it never leaks.

# Lesson 24: Gemini

Plan step 24, the second step of V1.1. Story 9.2 (answer with Gemini), ADR 0013.

By the end of this lesson `knowledge_assistant ask` can answer through Google AI Studio (Gemini) instead of the local Ollama model, with the
same prompt, the same citations and the same sources. The key lives in a file that Git ignores, the model list comes from Google's own API,
the errors of a hosted service (a wrong key, a used-up quota, an overloaded server) are explained in plain words, and the saved answer names
the provider. Ollama stays the default, so the assistant still works offline.

Numbers were measured on this laptop on 2026-12-18 (Apple M5 Pro, 48 GB, Colima, `ornith:35b` locally, Google AI Studio free tier over the
home network). They are single measurements of a service that is shared with other people: read them as "what happened", not as "what it is".

## Theory in short

**A hosted API is a different kind of dependency from a local server.** A local server fails only when you break it. A hosted one has a key
that can be wrong or leak, a quota that runs out, a rate limit, a server that is busy for reasons you cannot see, models that are renamed or
retired without a change on your side, and a price list or a data policy that can change. The code must expect each of these and say what
happened in words a person can act on.

**A key is a secret, and a secret has one home.** It goes in a file that Git ignores (`secrets.toml`) or in an environment variable, never in
`config.toml` (which is meant to be shared and committed as `config.example.toml`), never in a command line, a log, a trace, an error
message or a chat. The one place that reads it is the provider; everything else sees only the provider. A committed `secrets.example.toml`
shows where the key goes without holding one.

**The free tier is paid for with data.** On Google's unpaid tier the terms let Google use what you send and what it answers to improve its
products, and let human reviewers read it; on the paid tier they do not. For this project that means the question and the passages found in
Ihor's books and in Wikipedia leave the laptop. So the provider is marked `online`, the example file says so next to the key, and nothing
private should be asked there.

**Never retry silently.** An automatic retry hides the quota that is running out, doubles the load on a service that is already busy and
distorts every timing. The client is built with `max_retries=0`; a failed call is one failed call, the message says so ("The call was not
retried"), and a person decides.

**Do not copy a list that someone else keeps.** The names of Google's models change within months: a model that the list itself names was
refused on the day we measured (see "Measured"). The code therefore asks the API for the list, keeps only the models that write
text, and remembers the answer for a day.

**Mistakes to avoid.** (1) Printing the provider object or the settings while debugging: the key goes with it. Both hide it. (2) Trusting
an error message: the client library reads Google's error body only if it is an object, and Google sends a list, so the message was empty
("Error code: 503") until we read the body ourselves. (3) Choosing the model from a page of documentation: the first model we tried took
78 seconds to say "hi" (see "Measured"). Measure the model for the role it will play.

## Theory in detail

### Google AI Studio and its OpenAI-compatible endpoint

Google offers the Gemini API in two forms: its own (the `google-genai` SDK) and an OpenAI-compatible one, so that code written for OpenAI works
with a change of base URL and key. We use the second (ADR 0013): the same client, the same streaming, the same `POST /chat/completions`.
Facts from Google's documentation, read on 2026-12-18 (the pages show no date of their own; the terms say "Effective March 23, 2026"; the
old `ai.google.dev` addresses redirect to `aistudio.google.com/docs/...`):

- The base URL is `https://generativelanguage.googleapis.com/v1beta/openai/`; the key is sent as `Authorization: Bearer <key>`; the model
  list is `GET .../openai/models` and each item has an `id` ([OpenAI compatibility](https://aistudio.google.com/docs/openai)). The same page
  says that support for the OpenAI libraries "is still in beta", and that parameters it does not list are silently ignored.
- `reasoning_effort` is supported, with limits: `minimal` is refused on most models, and the page says that thinking cannot be turned off on
  Gemini 3 and 4 models; `"none"` is for the 2.5 models. This is why the provider sends `"low"` where the code asks for `"none"` (see below).
- Free of charge on the free tier: some models only ("Limited access to certain models"); others are "not available" there
  ([pricing](https://aistudio.google.com/docs/pricing)).
- The free tier is "Unpaid Services" in the [terms](https://aistudio.google.com/docs/terms): Google uses the content and the answers to
  "provide, improve, and develop" its products, human reviewers may read them, and the terms say not to send sensitive, confidential or
  personal information. Paid services do not use them for that and keep logs only to detect violations of the use policy. The terms also say
  that, for users in the EEA, Switzerland and the United Kingdom, only the paid services may be used. Where Ihor is, and so which
  case applies to him, is not something the project knows; it is his to check.
- Limits are of three kinds, per minute for requests (RPM), per minute for input tokens (TPM) and per day for requests (RPD); they are applied
  per project, not per key, and the daily one resets at midnight Pacific time; exceeding any one gives a rate-limit error
  ([rate limits](https://aistudio.google.com/docs/rate-limits)). The page lists the numbers of the free tier for some models only, and not for
  the text models we use: the live dashboard of AI Studio has them. We did not hit a quota in the measurements below, so the numbers are not
  in this lesson.

(The pages were read through a fetch tool on the day; the lines of the pricing page that the tool summarized rather than quoted were not relied on.)

### The key: `secrets.toml` and the environment

```toml
# secrets.toml (ignored by Git)
[gemini]
api_key = "..."
```

`config.py` has a new `[gemini]` section with `base_url`, `api_key`, `timeout_seconds` and the two settings of the model-list cache. The key is
a `SecretStr | None`, which prints as `**********` in `repr`, `str`, `knowledge_assistant config` and a JSON dump of the settings; only the
provider calls `get_secret_value()`. The settings come from, strongest first: `KA_` environment variables (so `KA_GEMINI__API_KEY` wins), then
`secrets.toml`, then `config.toml`, then the defaults. `.gitignore` lists `secrets.toml` (a test reads `.gitignore` to keep it that way), and
`secrets.example.toml` is committed with an empty `api_key`. Without a key `get_provider("gemini")` raises an `LLMError` that says where to
create one and where to put it.

Inside the provider the key is a dataclass field with `repr=False`, so printing a `GeminiProvider` does not show it, and every error text goes
through `scrub()`, which replaces the key with `***` in case a server echoes it back (a test sends a key in the error body and checks that it
is not in the message). The trace gets the provider name and the model only; the model list cache file holds the names and the time, and a
test checks the key is not in it.

### `GeminiProvider` (`providers.py`)

It is a `Provider` with `online=True` and four differences, each of them a method or a field, none of them an `if provider == "gemini"` in the
callers:

1. **Errors in plain words** (`explain_status`). The base class hands the status and Google's own message to the provider first. 400 with
   "API key not valid", 401 and 403 become "did not accept the key" with the place to fix it. 429 becomes "the free quota or the rate limit is
   used up", says the call was not retried, when the daily limit resets, and what else to do (another model, a paid project, the local
   model). 500, 502, 503 and 504 become "could not answer ... on Google's side, often passes in a minute". An unreachable server says so and
   names `[gemini] base_url`. A model that does not exist says to look in the model list. Google sends its errors as a list
   (`[{"error": {...}}]`); the client library shows only "Error code: 503" for that, so `error_text()` reads the body itself.
2. **The thinking level** (`reasoning_effort`). The code asks for `"none"` when it wants no thinking (the keywords). Gemini 3 and newer cannot
   turn thinking off and the documentation says `"none"` is for the 2.5 models, so the provider sends `"low"`, the lowest level that all of them
   accept. `"none"` itself was not tried against the API: the mapping rests on the documentation.
3. **The model list** (`list_models`): `GET /models`, a leading `models/` removed from the names, and only the names that write text: a
   Gemini or Gemma name without a word that marks another kind (`embedding`, `image`, `banana`, `tts`, `transcribe`, `live`, `omni`, `veo`,
   `imagen`, `audio`, `video`, `music`, `lyria`, `computer-use`, `robotics`). It is a rule on names, because the list call returns only
   the `id`; the first real call showed two kinds we had not listed (`computer-use`, `robotics`), and names we do not know, such as `gemini-decision-1`, are let through. The list is saved in `[gemini] models_cache` (default `library/models-cache.json`, ignored by Git) with the time and
   the address, and used for `[gemini] models_cache_hours` (24). A broken or stale file, or one made for another address, is ignored.
4. **No loading**: `can_load_models` stays `False`, so `serve` warms nothing and `eval models` refuses it, as designed in step 23.

### The saved answer names the provider

`answer_details` (and the variant without a search) take the provider and store it in the `details` JSON column next to the model:
`details->>'provider'`. A new column would have needed a migration and an old row has no provider, so the field is optional by nature. `ratings
export` has a `provider` field too. The trace already named the provider since step 23 (`provider` in the metadata of each model call).

### How to use it

```toml
# config.toml
[llm]
provider = "gemini"
answer_model = "gemini-3.5-flash-lite"
```

or only for one command: `KA_LLM__PROVIDER=gemini KA_LLM__ANSWER_MODEL=gemini-3.5-flash-lite uv run knowledge_assistant ask "..."`.
Picking the provider and the model in the chat is step 25.

## What the code does

- `src/knowledge_assistant/providers.py`: `GeminiProvider`, `is_text_model`, `error_text`; `Provider` got `scrub`, `explain_status` and
  `reasoning_effort` (no-ops in the base class), the key is `repr=False`, and `get_provider` knows `gemini`.
- `src/knowledge_assistant/config.py`: `GeminiSettings`, `PROVIDERS` and `GEMINI_BASE_URL`, `SECRETS_FILE`, and `secrets.toml` as a source.
- `src/knowledge_assistant/llm.py`: the thinking level goes through `provider.reasoning_effort`.
- `src/knowledge_assistant/chats/record.py`, `answer/ask.py`, `cli.py`, `api/app.py`, `chats/report.py`: the provider is saved with the
  answer and exported.
- `secrets.example.toml` (new), `config.example.toml` (the `[gemini]` section), `.gitignore` (`secrets.toml`, `library/models-cache.json`).
- `tests/test_gemini.py` (new, 22 test functions and 24 cases, no network: a local fake server stands for Google; `tests/conftest.py` records the `Authorization`
  header and can send a raw error body).

## Measured on this laptop

- **Tests:** 773 Python tests pass (749 before, 24 new; none skipped with Postgres up). The UI was not touched.
- **The model list, real:** 26 names after the filter, among them `gemini-3.5-flash-lite`, `gemini-3.8-flash`, `gemini-4-hydrogen`,
  `gemma-4-31b-it` and the aliases `gemini-flash-latest` and `gemini-pro-latest`. The key was accepted on the first call.
- **Latency of the same tiny request ("Say hi in one word"), one try each, spread over about 5 minutes:** `gemini-3.1-flash-lite` 0.9 s,
  `gemini-3.5-flash-lite` 3.7 s, `gemini-3.6-flash` 40 s, `gemini-3.7-flash` 97 s, `gemini-flash-latest` 101 s, `gemini-3.8-flash` 79 s on
  the first try and `503` ("high demand") on a later one, `gemma-4-31b-it` `503`, and `gemini-2.5-flash` `404` ("no longer available to
  new users"), although it is in the list. The big Flash models were slow or overloaded on the free tier at that time; the Lite models were
  fast. We cannot say from this whether it is the free tier, the time of day or the models.
- **A real `ask` on the same question both ways** (q02 of the evals, in Spanish: how many bones an adult and a newborn have), one run each,
  8 passages each:

  | | Gemini `gemini-3.5-flash-lite` | local `ornith:35b` |
  | --- | --- | --- |
  | search (keywords, search, rerank) | 12.5 s | 19.7 s |
  | prompt / answer tokens | 2,923 / 47 | 3,050 / 1,119 (47 s of thinking) |
  | first token / total time | 3.0 s / 3.1 s | 5.6 s (thinking) / 54.0 s |
  | answer | 206 bones for an adult [1][2]; a newborn has more than 270 [1] | 206 [1]; more than 270 [1] |

  The answers say the same, in the language of the question, with citation marks. We did not check whether source [2] in the Gemini answer
  supports the claim: one question is a demonstration, not an evaluation (the evals on each provider are step 26). The token counts of the
  stream come through (`include_usage` works on the compatible endpoint); no thinking text came back from Gemini, so the "thinking" line is
  absent.
- **A call that failed:** in the first Gemini run the keywords call got a `503`. `ask` printed the plain message ("could not answer (503) ...
  The call was not retried ...") and went on, as it always does when the keywords fail, searching with the question itself as the keywords. That
  answer was worse: Wikipedia had nothing and the answer said the sources do not give the number for a newborn. Nothing was retried silently
  and the cause was visible.
- **The answer saved with `--save`:** its row has `details->>'provider'` = `gemini` and the model `gemini-3.5-flash-lite`. The test chat was
  deleted afterwards.
- **Not measured:** a full eval run on Gemini, a rate-limit (429) from the real service, the free-tier numbers for the text models, `"none"` as a
  thinking level against the real API.

## What this does not do

- No choice of provider in the chat or in the API (step 25), no comparison of the providers on the evals (step 26), no README section for
  setting up Gemini (step 27: the key file is explained here and in `secrets.example.toml`).
- `check` does not test the Gemini key yet; a missing or wrong key shows up at the first call, with a message that says what to do.
- `ask` does not print a warning that the question and the passages go to Google; the UI marks online models in step 25.
- The text-model filter is a rule on names, not a fact from the API, and will need a name added when Google invents a new kind.
- The 429 and the quota messages are tested against a fake server only; the real service did not run out of quota in these measurements.

## Check

The tests (no network, no key needed):

```bash
uv run pytest -q
```

Put the key in the file yourself, in an editor; never paste it in a chat or a command line:

```bash
cp secrets.example.toml secrets.toml
```

The key is not shown, and the section exists:

```bash
uv run knowledge_assistant config | grep gemini
```

Git sees the example and not the real file:

```bash
git status --short secrets.example.toml secrets.toml; git check-ignore -v secrets.toml
```

The models of Google, text ones only:

```bash
uv run python -c "from knowledge_assistant.config import load_settings; from knowledge_assistant.providers import get_provider; print(get_provider(load_settings(), 'gemini').list_models())"
```

An answer through Gemini, with the same sources as the local one:

```bash
KA_LLM__PROVIDER=gemini KA_LLM__ANSWER_MODEL=gemini-3.5-flash-lite uv run knowledge_assistant ask "How many bones does an adult human skeleton have?"
```

A wrong key is explained (use a throwaway wrong value, in the environment only for this command):

```bash
KA_GEMINI__API_KEY=wrong KA_LLM__PROVIDER=gemini KA_LLM__ANSWER_MODEL=gemini-3.5-flash-lite uv run knowledge_assistant ask --no-search "hi"
```

## Interview angle

**Q: Where does an API key live in your project, and where must it never be?** In `secrets.toml`, which Git ignores, or in an environment
variable, which wins over the file. Never in `config.toml` (shared), the command line (shell history), a log, a trace, an error message or a
chat. The settings hold it as a secret string that prints as stars, the provider holds it in a field left out of `repr`, errors are scrubbed
of it, and tests check each of these. A committed example file shows the shape without a value.

**Q: What does a free tier cost you?** Data and reliability. On Google's unpaid tier the content and the answers may be used to improve its
products and read by reviewers, and in some regions only the paid tier may be used, so private questions do not belong there. The capacity is
shared: in our measurements the same tiny request took 1 s on one model and 100 s on another, and one returned `503`. A design that must be
reliable needs a paid tier or a local fallback, which is why Ollama stays a provider.

**Q: Why not retry a failed call?** A retry hides how close the quota is, adds load to a service that said it is busy and changes every
timing. A person can decide with the message in hand: wait, change the model, or switch to the local one. When retries are right (an idle
background job, a well-known transient error), they belong at a level that counts them, with a limit and a pause, and visible in the trace.

**Q: Why ask the API for the model list instead of writing the names in the code?** The names change and old ones are retired: `gemini-2.5-flash`
was in the list and answered `404` ("no longer available to new users") on the same day. The list also contains models that cannot write
text. We ask once a day, filter by name, and keep the answer in a cache file that is safe to delete.

**Q: The library showed "Error code: 503" with no text. What happened and how did you find it?** Google sends its errors as a list of objects
and the client library reads only an object, so the message stayed empty while the body had the reason. We found it by printing the body of the
failed call (not the headers, which hold the key) and added a function that reads both shapes. Lesson: when a library's error message is poor,
look at the raw response before guessing.

**Q: How do you know the Gemini answer is as good as the local one?** One question shows only that the path works. Quality is measured by the
eval set on each provider with the same judge (step 26), because the models differ in faithfulness and in following the citation rules, and
a fast answer that is wrong is worse than a slow one that is right.

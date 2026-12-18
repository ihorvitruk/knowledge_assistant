# ADR 0013: Model providers

Status: accepted, 2026-12-18

## Context

Epic 9 adds an online model next to the local one. V1 talks to one model server, Ollama, through its
OpenAI-compatible API (ADR 0002), and every model call lives in `llm.py`: the answer (`stream_chat`,
`astream_chat`), the keywords and the judge (`chat_json`). Three more functions use Ollama's own API:
`list_models` (`/api/tags`, the model picker), `loaded_model_info` (`/api/ps`, the memory line of `ask`) and
`load_model`/`unload_model` (`/api/generate`, the model comparison of step 15). The settings name one server
(`[ollama] base_url`) and one model (`answer_model`, `keywords_model`).

Decided with Ihor on 2026-12-18 (handoff, V1.1 decisions): the first online provider is Google AI Studio
(Gemini), because it has a free tier, one key and an official
[OpenAI-compatible endpoint](https://ai.google.dev/gemini-api/docs/openai); only the model calls move;
keys go in a separate `secrets.toml`; Ollama stays, so the assistant still works offline.

## Options

| Option | For | Against |
| --- | --- | --- |
| A. A small provider layer of our own over the OpenAI-compatible protocol | one client and one way of reading the stream for every provider; a new provider of the same protocol is a config block; we keep the timings and the cancellation of step 17 | a provider's own features that the protocol lacks are out of reach |
| B. Each provider's own SDK (for Gemini, `google-genai`) | every feature of the provider | a second way to stream, count tokens, cancel and report errors for each provider; more code to test |
| C. A library that wraps many providers (LiteLLM and the like) | many providers at once | a large dependency that hides how the calls work, against the learning guardrail; our timings and cancellation would go through its layer |
| D. Keep one `base_url` and point it at Gemini | no code at all | one provider at a time; no list of models for Gemini (`/api/tags` is Ollama's); no way to show which providers are ready |

## Decision

A. A provider is a name, an OpenAI-compatible address, how to find its key, and what it can do.

- **The calls.** Every provider takes the same chat call (`POST /chat/completions`, streamed for the answer,
  not streamed for JSON). The answer, the keywords and the judge ask for a model through the provider layer
  and never build a client themselves.
- **What each provider can do.** Listing the models is required: Ollama lists them with its own `/api/tags`,
  an online provider with its `GET /models`, filtered to text models. Loading and unloading a model and saying
  how much memory it takes are optional capabilities that only Ollama has; code that wants them asks the
  provider whether it has them, and prints "unknown" or skips the step when it does not.
- **Config.** `config.toml` names the default provider and model for the answer and for the keywords, and the
  address of each provider. A model is always named by two parts, provider and model, because names of
  different providers can look alike and Ollama's names already hold a colon.
- **Keys.** An online provider's key is read from `secrets.toml` in the project root, which Git ignores;
  `secrets.example.toml` is committed. Environment variables (`KA_...`) can override it, as for the config.
  A key is never printed, logged, or put in a trace or an error message. Ollama needs no key.
- **Gemini first.** Step 23 builds the layer with Ollama as the only provider and no change in the answers;
  step 24 adds Gemini as the second provider. Others that speak the same protocol (Groq, OpenRouter,
  Cloudflare Workers AI) are a config block when wanted, with no step of their own.
- **Retries.** As in V1 a failed call is not retried silently (it would distort the timings); a rate limit or
  a used-up quota is reported in plain words. Step 24 decides whether a wait-and-retry on a rate limit is needed
  for the evals.

## Consequences

- `llm.py` becomes a package or gets a neighbour module for the providers; the public calls (`stream_chat`,
  `astream_chat`, `chat_json`) keep their shape, so `ask`, the API and the evals change little.
- The settings move the model names out of `[ollama]` into a provider-neutral section; `[ollama]` keeps its
  address. `config.example.toml` and the README change with them.
- `check` and `/api/health` check each provider; one without a key is "not set up", not a failure (step 27).
- An online model sees the question and the found passages: the UI marks it (story 9.3), and the README says
  what the provider may do with the data (story 9.5). This is an accepted risk, not a ban.
- The evals record the provider of the answer, keywords and judge models (story 9.4), so runs on different
  providers are compared honestly.
- ADR 0002 stands for the local runtime: Ollama through its OpenAI-compatible API is now one provider among others.

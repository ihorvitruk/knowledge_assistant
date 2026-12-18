# Lesson 25: Model picker with providers

Plan step 25, the third step of V1.1. Story 9.3 (pick the provider and the model in the chat), ADRs 0009 and 0013.

By the end of this lesson the chat lists the models of each provider under the provider's name, and says plainly what each provider can do
right now. A provider that cannot answer (Ollama is not running, or has no models; Gemini has no key) is greyed out and a note says what to
do about it. A model that is online is marked, and the page says that the question and the found passages go to the provider. If nothing can
answer, the page still loads and says so. The choice goes with each question, and each answer shows its provider and model.

Numbers were measured on this laptop on 2026-12-18 (Apple M5 Pro, 48 GB, Colima, Ollama running, Google AI Studio free tier). The four states
were made on one machine by pointing the config at a closed port and by giving the Gemini key an empty value, so Ollama itself was never
stopped.

## Theory in short

**A picker shows what is possible now, not what was configured.** A configuration says what Ihor wants. A picker must say what can happen
today: a local server may be off, a key may be missing, a list may be empty. If the page hides what cannot be used, the person does not know
whether it is gone or broken. So an unavailable choice stays on the screen, greyed out, with the reason beside it and the next step in the
reason ("Open the Ollama app or run: ollama serve"; "put the key in `secrets.toml` as `[gemini] api_key`"). A hidden choice is a question;
a greyed one with a reason is an answer.

**Availability is data from the server, and the server never fails to give it.** `GET /api/models` used to fail with `502` when Ollama was
down, and the UI answered by hiding the whole picker. Now each provider is a row with `available`, `models` and `hint`; an error of one
provider becomes that row's hint, never the status of the whole route. The rule: **a status route reports a failure, it does not suffer it.**

**Privacy is shown at the place of the choice.** A model is either local or online, and the person decides per question. So the mark sits in
the list ("online" next to the model), in a line under the picker when an online model is selected (what is sent: the question and the
passages found in the library; what stays: the books and Wikipedia), and under each answer ("Answered by ... (Google AI Studio, online)").

**A default must never move the question online by itself.** When the configured model is not available, the page may fall back inside the
same provider (its first model), but it must not pick another provider. Moving from a local model to an online one is a privacy decision, and
it is the person's. So with Ollama down and Gemini up, nothing is selected, the question box is closed, and the page says "choose an available
model": one click on a Gemini model is a conscious choice.

**The same rule holds for every call of a question, not only the answer.** The keywords call (question to English keywords) also sends the
question to a model. If it went to the configured provider while the person had picked another, a "local" answer could still send the question
to Google. The keywords follow the chosen provider unless `[llm] keywords_provider` names one explicitly.

Mistakes to avoid: hiding what is unavailable; failing a status route because one part of it fails; choosing the fallback provider silently;
checking only the first call of a flow for privacy; showing a hint only in a tooltip.

## Theory in detail

### What the picker did before (found, then changed)

Before this step: `GET /api/models` returned the Ollama models only (`{"default": ..., "models": [...]}`) and `502` when Ollama did not answer.
The UI turned any failure into "no list" and drew no picker at all, so with Ollama down the local models vanished without a word; the question
went to the configured model and failed with `502` after the search. The request's `model` changed only the model name: the provider always
came from `config.toml`, so Gemini could not be picked in the chat. `serve` itself started fine without Ollama (the warm-up is a warning), and
the page loaded.

### The data: one row per provider

```json
{
  "default_provider": "ollama", "default_model": "ornith:35b",
  "providers": [
    {"name": "ollama", "label": "Ollama (this computer)", "online": false, "available": false, "models": [],
     "hint": "Ollama is not running at http://localhost:11434/v1. Open the Ollama app or run: ollama serve"},
    {"name": "gemini", "label": "Google AI Studio (Gemini)", "online": true, "available": true, "models": ["gemini-3.5-flash-lite", "..."], "hint": ""}
  ]
}
```

`providers.provider_status(settings, name)` builds a row and never raises: it builds the provider (without a key, `get_provider` raises an
`LLMError` that already says which key goes in which file, and that text becomes the hint), asks it for its models, and turns an error or an
empty list into `available=False` with a hint. The label and the `online` flag are in a small static table (`PROVIDER_FACTS`), because a
provider without a key cannot be built and still has to be drawn. The default is reported as the config says, even if it is unavailable; the
UI decides what to do with it.

Four states, four different hints: Ollama not reachable ("is not running ... ollama serve"), Ollama running with no models ("has no models ...
ollama pull <model name>"), Gemini without a key (the key text), Gemini that cannot be listed (a wrong key or no network: the provider's own
plain words, already scrubbed of the key).

### The request names the provider

`POST /api/chat` takes `provider` next to `model`. An unknown provider is `422`. The answer is written by that provider and the saved details
and the trace name it. A provider that cannot be built (no key) is refused with `502` and its plain text **before** the search, so the person
does not wait several seconds for a failure that was certain.

The search function got an optional fourth argument, `llm`: the model settings the question goes to. The keywords call is made with them.
The rule in `_answer`: if the person chose another provider than the configured one and `keywords_provider` is not set, the keywords use the
chosen provider and its model (the configured keywords model belongs to the configured provider and would not exist elsewhere). If
`keywords_provider` is set, Ihor decided and it stays. A test pins this: config says Gemini, the person picks a local model, and the keywords
settings in the search call are local.

### The page: pure rules, then drawing

`ui/src/models.ts` holds the rules as pure functions, tested without a browser:

- `defaultChoice`: the configured model if its provider is available; the provider's first model if only the model is missing; **nothing** if
  the provider is down.
- `validChoice` / `effectiveChoice`: the person's choice if its provider is still available and still lists the model, else the default.
  A provider can disappear between two questions; a stale choice is dropped, not sent.
- `choiceKey` / `choiceFromKey`: the value of one `<option>`, `provider|model`; model names may contain `:` and `/`, so the split is at the
  first `|`.

`useChatApp` keeps the choice and computes `selected` and `canAsk`. `canAsk` is false only when a model list is known and nothing is
selected; without a list (the route failed, an old server) the page asks as before and the server's default answers. `send` does nothing when
`canAsk` is false: the composer is disabled too, but the rule is in the code, not only in the look.

`ModelPicker.tsx` draws a drop-down (a button and a listbox, not a native `<select>`). **Nothing about the providers is on the page until the
list is open**: the button shows only the selected model (with an "online" badge if it is online, and the privacy sentence as its tooltip). In
the list, an unavailable provider is a greyed group header with no models and an (i) button: its tooltip and its click show the hint ("Ollama is
not running ... ollama serve"). An online model's row has the badge and the same tooltip. This was the second version: the first put the hints in a
band under the header, and Ihor, trying it, said they should not sit on the screen all the time but appear only in the list. The price of leaving the
native `<select>`: our own keyboard and focus code (Enter, Space, Escape, click outside). A native select cannot hold an icon or a hover tooltip.

### A model with no free quota: learned from the failure

Google's model list does not say which models have a free quota, and asking costs a call per model, so the page cannot know in advance. The
rule instead: the first question to such a model fails with Google's 429 `limit: 0` (now a `NoFreeQuota` error with plain words: waiting will not
help, choose another model), and the server **remembers** the model **in memory** until it stops (no file: Ihor's choice; after a restart the model is choosable again until one question fails). The Gemini API cannot say it beforehand: the model list has only per-request token limits (`inputTokenLimit`, `outputTokenLimit`), the same for a model with `limit: 0` and one that works. The page reads the list again after a failed question, so the model is greyed out at once, without a reload. From then on `GET /api/models` lists it under `blocked` and the picker shows it greyed out with an (i), not choosable. An ordinary
429 (a burst) is not remembered. If every model of a provider is blocked, the provider is unavailable with its own hint.

### When nothing can answer: what the chat does

The history stays fully usable: the chat list, opening old chats, reading, rating, deleting. "+ New chat" also works (it only empties the
screen). Only asking is closed: the question box is disabled and says why, and the empty screen replaces "Ask your books and Wikipedia" with "No model
can answer right now. Your earlier chats are still here to read and rate. Open the model list to see why." The reason: the books and the old answers
do not need a model, so the page does not pretend to be dead, and the one thing that is closed says what to do. (Checked in the browser with both providers unavailable:
an old chat opened, with its sources and rating, and the question box stayed closed.)

### The four states

| State | Button | Inside the list | Question box |
| --- | --- | --- | --- |
| both available | the configured model | both groups, models and "online" badges | open |
| Ollama down | "Choose a model..." | Ollama group greyed, (i) says why; Gemini models choosable | closed until an available model is chosen |
| no Gemini key | the local default | Gemini group greyed, (i) says which key goes in which file | open |
| both unavailable | "No model is available", nothing to choose | both groups greyed, both (i) | closed; its text says to open the model list |

## What the code does

- `providers.py`: `ProviderStatus`, `provider_status` (never raises), `provider_statuses`, `PROVIDER_FACTS`.
- `api/schemas.py`: `ProviderOut`, the new `ModelsOut` (`default_provider`, `default_model`, `providers`); `ChatRequest.provider`, checked against `PROVIDERS`.
- `api/app.py`: `GET /api/models` never fails; `_answer` builds the writer and the keywords settings from the chosen provider, refuses an unbuildable provider before the search, and records the chosen provider in the answer.
- `cli.py`: the search takes `llm=` and makes the keywords with it (the CLI does not pass it).
- UI: `models.ts`, `ModelPicker.tsx`, `useChatApp.ts` (`choice`, `selected`, `canAsk`), `api.ts` (`Choice`, `ask` sends the provider), `AnswerFooter.tsx` (`providerNote`: "Answered by gemini-3.5-flash-lite (Google AI Studio, online)"), `App.tsx` and `styles.css`.

## Measured on this laptop

- **Tests:** 786 Python (14 new in `tests/test_api.py` for the four states, an unreachable Gemini, the provider in the question, the keywords rule, the refusal without a key, an unknown provider; they replace the two old models tests, and 1 new in `tests/test_gemini.py` for a 429 with `limit: 0`, so 773 became 786) and 93 UI (29 new: `models.test.ts`, `ModelPicker.test.tsx` draws each of the four states, `useChatApp` and `api` tests, `providerNote`). All hermetic: the fake Ollama serves both providers' lists, a closed port is "down", the key is a made-up string, and the tests run in an empty folder so the real `secrets.toml` is never read.
- **Real browser, built-in pane, real `serve` on a spare port** (Ihor's own port was not touched): (1) both available: both groups, `ornith:35b (default)` selected, no warning; choosing `gemini-3.5-flash-lite` showed the online line, and a real question answered "Answered by gemini-3.5-flash-lite (Google AI Studio, online) in 36 s" (keywords on Gemini too, as the rule says). (2) Ollama down (the config pointed at a closed port): Ollama group disabled, nothing selected, question box closed with "Choose an available model above to ask", Gemini selectable. (3) Gemini key empty: Gemini group disabled with the key hint, `ornith:35b` selected, box open. (4) both: picker disabled, "No model can answer right now", both reasons, box closed. The page loaded in all four.
- **Cost of the route:** `GET /api/models` with both providers up takes 21 to 45 ms (the Gemini list is cached for 24 hours); with Ollama down the Ollama row costs under 1 ms (a refused connection).

## What this does not do

- **The list is read when the page loads.** If Ollama is started afterwards, reload the page. 
- **A slow or hanging provider slows the route.** The Gemini list is cached, but the first call after 24 hours waits for Google; there is no separate short timeout for the list.
- **A key that is present but wrong** is found only when the list is asked (the list needs the key), so it shows as unavailable with Google's words; a key that works for the list but has no quota is found only when a question is asked. A **model** can also have no free quota at all: the list shows it, and the question fails with a 429 whose text says `limit: 0` (found by Ihor with `gemini-4-neon`; the error now says that waiting will not help and to choose another model).
- **An explicit `keywords_provider`** sends the question to that provider whatever model is chosen. That is Ihor's configuration, so the picker does not warn about it.
- **`ask` and the evals** do not use the picker; they read `[llm]` from the config, as before.
- No model has a size, speed or price next to its name; step 26 chooses the defaults by measurement.

## Check

The tests, with nothing running:

```bash
uv run pytest -q
cd ui && npm test && npm run build
```

The four states with a real server (the first one needs Ollama running and your key in `secrets.toml`). Use a spare port; each command loads the models for about 6 s:

```bash
KA_API__PORT=8011 uv run knowledge_assistant serve
```

```bash
KA_API__PORT=8011 KA_OLLAMA__BASE_URL=http://127.0.0.1:1/v1 uv run knowledge_assistant serve
```

```bash
KA_API__PORT=8011 KA_GEMINI__API_KEY= uv run knowledge_assistant serve
```

```bash
KA_API__PORT=8011 KA_GEMINI__API_KEY= KA_OLLAMA__BASE_URL=http://127.0.0.1:1/v1 uv run knowledge_assistant serve
```

Open http://127.0.0.1:8011/ for each, and read what the route says without a browser:

```bash
curl -s localhost:8011/api/models
```

What to see: in each state the page loads; the unavailable provider's group is grey and a line under the header says why and what to do; selecting an online model shows the line "your question and the passages found in your library are sent to ..."; with both unavailable the question box is closed and the page says that no model can answer. Stop each server with Ctrl+C before starting the next one (a stopped server's port can stay busy for about a minute).

## Interview angle

**Q: What did you do when a part of the system a status endpoint depends on was down?**
A: The endpoint reports it instead of failing. `/api/models` had returned `502` when Ollama was down and the UI hid the picker, so the person saw nothing and no reason. Now each provider is a row with `available` and a `hint`; the route is always `200`, the UI greys out the broken provider and shows the next step. A status route that fails together with what it reports tells you nothing at the moment you need it.

**Q: How did you decide which model the page selects when the configured one is not available?**
A: Inside the same provider, the first model; across providers, never by itself. Falling back from a local model to an online one would send the user's question to a third party without a decision. So with Ollama down the page selects nothing and closes the question box until the person picks an online model. A convenient default is a bug when it changes who sees the data.

**Q: Where did privacy leak possibly, apart from the answer call?**
A: In the keywords call, which also sends the question to a model. If it kept using the configured provider, a person who picked a local model could still send the question to Google. The keywords now follow the chosen provider unless one is set explicitly in the config. When a privacy promise is made at one point, list every call that carries the data.

**Q: Why did you replace the native `<select>` with your own drop-down?**
A: The first version used `<select>` with disabled groups and put the reasons in a band under the header. Trying it, Ihor said the reasons should not occupy the screen all the time, only appear in the list, as an (i) next to the greyed provider. A native select cannot hold an icon or a tooltip, so the list became our own component, and we took on its keyboard, focus and ARIA roles (`listbox`, `option`, `group`). Show information where the decision is made, not where it is always in the way.

**Q: How is the choice rule tested?**
A: As pure functions (`defaultChoice`, `effectiveChoice`) with a table of the four states, then a component test that draws each state and checks the disabled groups, the notes and the selected value, then hook tests that the request carries the provider and that nothing is sent when nothing can answer. The backend tests send real requests to fake provider servers and check which server received the question and which settings the keywords call got.

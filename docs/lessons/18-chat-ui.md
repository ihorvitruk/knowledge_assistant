# Lesson 18: Chat UI

Plan step 18. Stories 4.1 (ask and get the answer), 4.3 (keep past chats) and 4.4 (pick the model). ADR 0009.

By the end of this lesson `knowledge_assistant serve` also shows a chat in the browser at `http://127.0.0.1:8000/`: a list of past chats on the left, the questions and answers in the middle, a model picker on top, a Send button that turns into Stop while an answer is written. The
sources list, the details panel and the rating are not here: steps 19 and 20 add them in the places this step leaves for them.

All numbers were measured on this laptop on 2026-12-15 (`ornith:35b`, the real library, Node 26.7, the built-in browser pane of the Claude app).

## Theory in short

**The problem.** A chat is a small program that runs in the browser, not on the server: it must keep a list of chats, the open chat, and a question that has been sent and is not answered yet, and it must draw all of that again every time one of them changes.
Our answer takes 60 to 120 seconds, so the screen spends most of its life in the "waiting" state, and that state has to be clear and has to have a way out (Stop).

**React and TypeScript.** React draws the screen from state: you describe what the screen looks like for the current values, and React changes the page when a value changes. TypeScript adds types, so the shape of the JSON that the API sends (`ChatReply`, `ServerMessage`) is written once and
the compiler finds every place that uses it wrongly. **Vite** is the tool that builds the files: a dev server for work (reloads at once) and `npm run build` that writes plain `.html`, `.js` and `.css` files into `ui/dist/`. Nothing of the build runs in production: FastAPI only sends those files.

**assistant-ui** is a library of chat parts without a look: the thread, the message, the composer (the input with Send and Stop), the thread list. It does the dull and hard parts (scroll to the bottom, Enter to send, the Stop button while running, keyboard use). We give it the messages and
what to do on "new question", "stop", "open chat", "delete chat"; it tells us what to draw. The look is our own small CSS file.

**Decision against ADR 0009's plan: an external-store runtime, not a local runtime.** The ADR planned assistant-ui's *local runtime* (it keeps the messages itself and calls one adapter function) with a *remote thread list adapter*. When we read the library (version 0.15), that
did not fit: the local runtime owns the messages, but ours live on the server, and its remote thread list wants to create an empty thread before the first question, while our server makes a chat only together with its first question. The **external-store runtime** says: "you own the state, I draw
it". It fits our server exactly, it is less magic and easier to learn. The ADR has the update.

**What we decided.** The UI talks only to our API. A question in flight is a state of the screen, not a message of the chat: a stopped or failed question is saved nowhere (step 17), so after Stop it stays on the screen with a note and disappears at the next action. One question
at a time: while one runs the model picker is locked, Send is Stop, and a `429` from another tab is explained in plain words.

## Theory in detail

### How the files reach the browser

Two ways, the same code:

- **Work:** `npm run dev` in `ui/` starts Vite on `127.0.0.1:5173`. It reloads the page when a file changes. Vite passes every `/api/...` request to `127.0.0.1:8000` (`server.proxy` in `vite.config.ts`), so the browser sees one address and the API needs no CORS.
- **Daily use:** `npm run build` writes `ui/dist/`; `serve` sends `index.html` at `/` and the files Vite made (hashed names such as `assets/index-C_DvBdUv.js`) under `/assets`. Same address as the API; nothing to start but `serve`. `ui/dist/` and `ui/node_modules/` are not in Git (Ihor's choice: Git holds the source, not the build).

FastAPI matches routes in order, so `/api/...` and `/docs` are registered first and `/` and `/assets` last: the UI can never hide an API route. If `ui/dist/index.html` does not exist, `/` shows a short page that says how to build it, and the API works anyway.
The `/assets` folder is mounted when the server starts, so after the first build `serve` must be restarted (the page itself is read on every request).

### One hook holds the state (`useChatApp.ts`)

Everything the screen knows is in one hook: `chats` (the list), `chatId` (the open chat, `null` = a new chat that is not saved yet), `saved` (the open chat's messages as the server has them), `turn` (the question in flight, or `null`), `models`, `model`. Its functions are the things a
person can do: `send`, `stop`, `open`, `remove`. The components only read these and call these. That is a pattern worth keeping: the logic is a plain function of events, testable without drawing anything (`tests/useChatApp.test.tsx`).

`turn` has three shapes: `waiting`, `stopped`, `failed` (with the text and whether it was a `429`). When the server answers, the question and the answer **as saved** (with their ids) are added to `saved` and `turn` goes back to `null`: the screen shows what the database holds, not a guess.

Two details that were bugs on the way: (1) when the person opens another chat while a question runs, the request is aborted; the abort would then land in `send`'s `catch` and show "Stopped" in the other chat, so `send` first checks that it is still the current request; (2)
`fetch` rejects with an `AbortError` on Stop, which is not an error to show, so `api.ts` passes it through and everything else becomes an `ApiError` with plain words (`busy` for `429`, `unreachable` when the network fails, `failed` with the API's own `detail` text otherwise).

### From our messages to assistant-ui's (`thread.ts`)

assistant-ui wants messages as `{ role: "user" | "assistant", content, status }`. `toThreadMessages` converts: a `question` becomes a user message, an `answer` becomes an assistant message with `status: complete` and the server's answer object in `metadata.custom`
(model, keywords, cited, sources, details: step 19 reads them from there). The turn in flight becomes a user message plus an assistant message with status `running` (a working indicator), `incomplete/cancelled` (stopped) or `incomplete/error` (failed). So Stop, errors and `429` use the library's own states.

### Drawing the answer (`App.tsx`)

- **Markdown and citation marks.** The model writes Markdown (`**bold**`, lists), so the text is drawn by `react-markdown` (`AnswerText.tsx`; raw HTML is shown as text, not run, and `javascript:` links are dropped). Before that `citationsToLinks` turns each `[n]` into the Markdown link `[n](#cite-n)`, and the renderer's link component draws such a link as a small badge. One trick, no parser of our own. They do nothing yet: step 19 makes a badge open its source (`data-source="n"` is already on it).
- **Working indicator.** A spinner, "Searching the library and writing the answer…", the seconds passed (a timer that ticks once a second) and, after 20 seconds, "This is normal: an answer takes 60 to 120 seconds. Press Stop to cancel."
- **Stop.** The composer shows Send, or Stop while running. Stop aborts the `fetch`; the server stops the model (step 17).
- **Errors.** The API's own text (`Ollama is not reachable at …`) in a red box; a `429` as "Another question is still being answered. Wait for it, or stop it, then ask again."; network down as "The server does not answer. Is `knowledge_assistant serve` running?".
- **Places for later steps.** `AnswerFooter` (under each answer: now "Answered by <model> in <time>"; the time is the search plus the model, summed from the saved `details`; the details panel of step 19 shows each step's time is where step 19 puts the sources and the details panel and step 20 the rating buttons.

### What assistant-ui gave and what it cost

It gave the thread list with a "new chat" button and per-chat delete, the thread viewport (autoscroll), the composer (auto-growing input, Enter sends, Shift+Enter is a new line, Send/Stop) and the message model. It cost: the package is large (the built bundle is 634 kB, 191 kB gzipped,
which is nothing on `127.0.0.1`), the API is new and moves (version 0.15 has "unstable" and "deprecated" notes in its types, so the version is pinned by `package-lock.json`), and its remote thread list does not fit a server that creates a chat with its first question. About the ADR's open question
(how sources and details ride along with a message): they are in the message's `metadata.custom`, and the message component reads them with `useAuiState`.

## What the code does

- `src/knowledge_assistant/api/app.py`: `_serve_the_ui` mounts `/assets` and serves `index.html` at `/` (or the "not built" page). `config.py`: `[api] ui_dir = "ui/dist"`.
- `ui/src/api.ts`: the typed calls and `ApiError`. `ui/src/thread.ts`: conversion, citation splitting, seconds. `ui/src/useChatApp.ts`: the state. `ui/src/App.tsx`: the screen. `ui/src/theme.ts`: light or dark theme (button in the header; the choice is kept in the browser, the first time the system setting decides; the colours are CSS variables, `:root[data-theme="dark"]` changes them). `ui/src/styles.css`: the look (no CSS library).
- `ui/tests/`: 31 tests with Vitest: the conversion, the API errors, and the hook against a fake `fetch` (the question in flight, Stop, `429`, a failure, open, new, delete, leaving a chat while a question runs).

## Measured on this laptop

The real stack through the browser pane: `serve` (models loaded in 3.8 s, the answer model in 9.1 s), then the question "How do I make river water safe to drink?" asked in the UI. The reply came after about 77 s: search 5.2 s, the model 71.8 s (3,138 prompt tokens, 4.0 s to the first token, 2,707 tokens written),
5 of the 8 passages cited. The indicator counted the seconds, showed the "this is normal" line from the 20th second, and the answer appeared with its badges and "Answered by ornith:35b". The chat was added to the list at once and was deleted afterwards (chat 1, Ihor's, was not touched).

With a fake answer (the real routes and a throwaway database, a question that waits): Stop returned the screen to a ready state in under a second with "Stopped. Nothing was saved."; a failed question showed the API's text; a second question in another request during an answer showed the `429` text;
after a page reload the chat list came back and a click opened the chat with its saved messages; a follow-up question went into the same chat (the list still had one chat); "New chat" cleared the thread; delete removed the chat from the list and the database.

Build: `npm run build` 0.3 s, `ui/dist/` 628 KB. Tests: Python 673 before, **678** now (4 in `test_api.py` for serving the UI, 1 in `test_config.py`); UI: **31** (`npm test` in `ui/`).

## What this does not do

- **No sources list, no details panel, no rating.** Steps 19 and 20. The badges are not links yet.
- **Markdown is basic.** Bold, lists, code, tables and links are drawn (react-markdown with GitHub tables, single line breaks kept); no syntax colours for code, no maths. Links open in a new tab.
- **No streaming.** The answer appears all at once (ADR 0008).
- **No titles you can edit, no search in chats, no archive.** A chat is named after its first question (step 16).
- **The sidebar is hidden on a narrow window** (under 700 px): the chat list needs a menu button, not done. The UI is made for a laptop screen.
- **One browser tab at a time is the intended use.** A second tab asking during an answer gets the `429` text.
- **No UI test that draws the whole screen in a browser.** The state is tested; the drawing was checked by eye (below).

## Check

The tests: Python and UI.

```bash
uv run pytest -q
```

```bash
cd ui && npm install && npm test
```

Build the UI (needs Node.js; `ui/dist/` appears):

```bash
cd ui && npm run build
```

Start the server and open the chat (Ollama, Qdrant, Kiwix and Postgres must run):

```bash
uv run knowledge_assistant serve
```

Then open `http://127.0.0.1:8000/` in a browser. Ask a question (about a minute): the seconds count, the answer comes with `[n]` badges. Ask another one and press Stop: the screen says "Stopped. Nothing was saved.", and the chat list has no new chat for it.
Reload the page, click the chat in the list: the answer is there. Hover a chat and press `×` to delete it. Pick another model in the top bar and ask: the line under the answer names it.

To work on the UI with reloads, keep `serve` running and in another terminal:

```bash
cd ui && npm run dev
```

and open `http://127.0.0.1:5173/`.

## Interview angle

**Why is the chat state in a hook and not in the components?**

The logic (send, stop, open, delete, what to show when) is the part that has bugs and the part worth testing. As a hook over a typed API module it is a plain function of events: the tests give it a fake `fetch` and read the values. The components stay thin and only draw.

**Why an external-store runtime and not assistant-ui's local runtime?**

The local runtime keeps the messages itself; ours are owned by the server (Postgres), and the server makes a chat together with its first question, which its remote thread list cannot express. With an external store we own the state and the library only draws it. The cost is that we write the state code; the gain is that nothing is hidden.

**How does Stop work end to end?**

The Send button becomes Stop while a request runs. Stop calls `abort()` on the `AbortController` given to `fetch`; the browser closes the connection; the server sees the disconnect and cancels the model call (lesson 17). On the screen the question stays with "Stopped, nothing was saved", because the server saved nothing.

**How do you stop a late answer from appearing in the wrong chat?**

Each request remembers its own `AbortController`; opening another chat clears the current one and aborts the request, and the request, when it settles, checks that it is still the current one and returns without touching the state.

**Why no streaming and what does the UI do instead?**

ADR 0008: V1 returns the whole answer. The UI shows a spinner, the seconds passed, and after 20 seconds a line that says the wait is normal, so the person is never left guessing whether it hung.

**How is the built UI served, and why in this order?**

FastAPI serves `ui/dist` at `/` and `/assets`, registered after the API routes, so an API route can never be hidden by a file. One process, one address, no CORS. In development Vite's proxy gives the same single address.

**Why is `ui/dist` not in Git?**

It is a build product: minified, hashed names, a noisy diff for every change. Git holds the source; `npm run build` makes the files. The cost is that Node is needed once, to build; running needs none.

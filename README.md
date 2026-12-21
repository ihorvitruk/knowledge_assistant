# Knowledge Assistant

A local assistant that answers questions from my books and offline Wikipedia, with sources.
By default nothing leaves the laptop: the answer model runs in Ollama, the search runs in our own code, and the
books and Wikipedia stay on disk. Since V1.1 you can also pick an online model (Google AI Studio, Gemini) for a
question; then the question and the passages found for it go to Google (see "Online models (optional)" below).
It is a learning project: every part is built from scratch and explained in a lesson, one lesson per step.

**Status:** V1.1 is released (plan steps 0 to 27, 2026-12-19): V1 plus an online model as a second choice, see
[`docs/release/v1.1.md`](docs/release/v1.1.md). V1 was released on 2026-12-15 (plan steps 0 to 22). The chat in the browser answers with `[n]` citations, shows the
sources and the details of each answer, and takes a thumbs up or down. What V1 does, measured, and what it does not do is in
[`docs/release/v1.md`](docs/release/v1.md): on a hand-built set of 25 questions in 6 languages it invents no answer when the library
has none, ignores planted instructions, and answers in the question's language; the right source reaches the model for 76% of the questions,
and an answer takes about 47 s (median) on the laptop.

## What you need

- A Mac with Apple silicon (the embedding model and the reranker run on its GPU) and enough memory for the
  answer model. The design assumes 48 GB; the default model `ornith:35b` takes about 21.5 GB. A laptop with
  16 GB cannot run it: choose a smaller model in `config.toml` (`[llm] answer_model`). See "Memory" below.
- About 90 GB of free disk with the full library below (Wikipedia is 49 GB, the answer model 21 GB).
- [uv](https://docs.astral.sh/uv/) (it installs Python 3.14 itself), [Node.js](https://nodejs.org/) (to build the chat page; Node 26 was used),
  [Ollama](https://ollama.com/), and a Docker runtime with `docker compose` (Colima, installed with
  `brew install colima docker docker-compose`, was used; Docker Desktop should also work but was not tried).
- Your own books and ZIM files. They are not in Git.

## Memory

The Mac's memory is shared by the GPU and the programs (unified memory). What the stack takes, from the memory budget in
`docs/architecture/README.md`. Most numbers are estimates; only the ones marked "measured" were measured, and the sum of the
whole stack was never measured at once.

| What | Memory |
| --- | --- |
| macOS and the open apps | 8 to 10 GB (estimate) |
| The answer model's weights | the model's size: `ornith:35b` 21.5 GB (measured), `qwen3.8:27b` 19.8 GB (measured) |
| The model's context cache | 2 to 4 GB (estimate) |
| Embedding model and reranker (our code, on the GPU) | 3 to 4 GB (bge-m3 measured: 2.3 GB) |
| Qdrant, Kiwix, Postgres (Docker) | about 2.5 GB together (estimate); the Docker VM is set with `colima start --memory 8` |
| Langfuse, only with tracing | 2.2 to 2.5 GB (measured) |

So everything except the answer model's weights takes about 15 to 20 GB, and the total is 33 to 38 GB with a 18 to 21 GB model.
A smaller model lowers the second line only: on a 16 GB Mac there is no room left for the rest, so it needs a very small model,
no tracing, and it will be slow. Not tried on such a machine yet.

## Set up

Each step is one command or two. Nothing is hidden in a script; `knowledge_assistant check` (step 6) tells you in
plain words what is still missing, and what to do about it.

### 1. Clone and install the Python code

```bash
git clone <this repository> knowledge_assistant
cd knowledge_assistant
uv sync
```

Run every later command from this folder (the project root): paths such as `library/` and `migrations/` are relative to it.

### 2. Get the answer model

Ollama runs natively on the Mac, not in Docker (the Docker VM has no GPU). Start it (open the app, or `ollama serve`), then:

```bash
ollama pull ornith:35b
```

The model name is a setting (`[llm] answer_model`), see "Settings" below.

### 3. Get the model files for our own code

The embedding model (bge-m3, 2.3 GB) and the reranker (bge-reranker-v2-m3, 2.3 GB) are loaded by our own code, so they
live in `models/`, not in Ollama:

```bash
mkdir -p models/bge-m3 models/bge-reranker-v2-m3
for f in config.json tokenizer.json sparse_linear.pt pytorch_model.bin; do curl -L -o models/bge-m3/$f https://huggingface.co/BAAI/bge-m3/resolve/main/$f; done
for f in config.json tokenizer.json model.safetensors; do curl -L -o models/bge-reranker-v2-m3/$f https://huggingface.co/BAAI/bge-reranker-v2-m3/resolve/main/$f; done
```

To check a download, compare the checksum of the big file with the one the publisher lists (lesson 5 shows the command).

### 4. Put the library in place

- **Books:** copy your books (PDF with a text layer, EPUB, DOCX, TXT) into `library/books/`.
  A scanned PDF with no text layer is skipped and reported.
- **Book titles (optional):** citations name the book. The program finds titles itself; to set or correct one,
  copy `library/catalog.example.toml` to `library/catalog.toml` and edit it.
- **Wikipedia and other ZIM files:** download ZIM files from <https://download.kiwix.org/zim/> into `library/zim/`.
  `docs/library/reading-list.md` lists the files this project uses with their sizes. One small file is enough to start
  (for example `zimgit-water_en_2024-08.zim`, 20 MB); Wikipedia itself is 49 GB.

### 5. Start the services

```bash
colima start --cpu 4 --memory 8
docker compose up -d
```

(With Docker Desktop, skip the first line.) Keep the project folder inside your home folder: Colima shares only
that with its VM, and outside it Kiwix sees an empty `library/zim` and restarts again and again (found when the setup was
tried in a folder under `/tmp`). This starts Qdrant (the book index), Kiwix (Wikipedia and the other ZIM
files) and Postgres (the chats). They listen on `127.0.0.1` only. If a port is taken by another program, the container
does not start: find the program with `lsof -nP -iTCP:<port> -sTCP:LISTEN` and stop it, or change the port in `docker-compose.yml`
and in `config.toml`.

### 6. Check the setup

```bash
uv run knowledge_assistant check
```

One line per part: Qdrant, Kiwix, Postgres, Ollama and its models, Google AI Studio (the Gemini key), the model files,
the books, the book index, the chat database, the chat page (and Langfuse, if tracing is on). Without a Gemini key its line
is still `ok` and says that the online model is off: it is optional (see "Online models" below). A part that is not ready says what is wrong and what to do,
for example `what to do: build it with: uv run knowledge_assistant index`. Do the steps below, and run `check` again until
every line says `ok`.

### 7. Index the books

```bash
uv run knowledge_assistant index
```

The first run reads, cuts and embeds every book (21 books, 10,917 passages took about 5 minutes). A second run does only
what changed. Then try the search:

```bash
uv run knowledge_assistant search books "how do I make water safe to drink?"
```

### 8. Make the chat tables

```bash
uv run knowledge_assistant chats migrate
```

(`serve` and `ask --save` also do this by themselves; the command lets you do it, and see it, on purpose.)

### 9. Build the chat page

```bash
cd ui
npm install
npm run build
cd ..
```

### 10. Ask the first question

In the terminal (it answers in the language of the question, with `[n]` citations and the sources under it; expect about a minute):

```bash
uv run knowledge_assistant ask "how do I make water safe to drink?"
```

In the browser:

```bash
uv run knowledge_assistant serve
```

Open <http://127.0.0.1:8000>. Stop it with Ctrl-C. The first question after a start is slower while the models load.

## Online models (optional)

The default is the local model, and it needs nothing from this section. If you want to pick an online model for some
questions, the assistant can use Google AI Studio (Gemini). Only the model calls move there (the answer and the English
keywords for the Wikipedia search). The embeddings, the reranker, the book index, Wikipedia, the chats and the tracing stay on
your laptop.

**What leaves the laptop.** For each question sent to an online model: the question, the passages found for it (pieces of your
books and of Wikipedia, about 3,000 to 5,000 tokens) and the keywords request. Never the books as files, never your chats.
The chat page marks an online model with a badge. The default never moves online by itself: you must pick the model.

**What Google may do with it.** On the free tier ("Unpaid Services" in Google's terms) Google may use what you send and what the
model answers to provide, improve and develop its products, and human reviewers may read it. On the paid tier it may not.
The terms also ask you not to send sensitive or confidential content on the free tier, and (as of 2026-12-18) people in the
European Economic Area, Switzerland and the United Kingdom may use only the paid services. These are the terms as we read them
on 2026-12-18; they change, so read the current ones before you turn this on: <https://aistudio.google.com/docs/terms>
(pricing and the free tier: <https://aistudio.google.com/docs/pricing>). If your books or questions are private, keep the local model.

**Get a key and turn it on.**

1. Open <https://aistudio.google.com/apikey>, sign in with a Google account and create an API key. The free tier needs no card.
2. Copy the example and put the key in it. `secrets.toml` is ignored by Git; never put a key in `config.toml`, a chat or a commit:

   ```bash
   cp secrets.example.toml secrets.toml
   ```

   Then edit `secrets.toml` so it holds `[gemini]` and `api_key = "<your key>"`. Or set the environment variable
   `KA_GEMINI__API_KEY` instead (it wins over the file).
3. Check it. The line `gemini` says whether the key is missing, refused or accepted (it never prints the key). With a key set, every `check` asks Google whether it accepts the key (`GET /models`); no question or passage is sent:

   ```bash
   uv run knowledge_assistant check
   ```

4. Restart `serve` and open the model picker in the chat: the Google AI Studio models are listed under their own name. A provider
   without a key is greyed out with a hint. In the terminal: `KA_LLM__PROVIDER=gemini KA_LLM__ANSWER_MODEL=<model> uv run knowledge_assistant ask "..."`.

**What the free tier allows.** Some models only, with limits per minute and per day that Google changes and that its docs do not
list for every model: <https://aistudio.google.com/docs/rate-limits>. A model with no free quota answers `429` with `limit: 0` and
the assistant says so in plain words; a used-up quota resets at midnight Pacific time. Nothing is retried by itself, and
`[gemini] min_seconds_between_requests` spaces the calls of an eval run. Measured on 2026-12-18, the `flash-lite` models answered in
1 to 3 seconds and passed the eval gate; the bigger ones were often slow or refused (`docs/release/v1.1.md`, lesson 26).

## Stop and start

Your data is in Docker volumes (the book index, the chats) and in the folders `library/`, `models/`: stopping the stack never
deletes it.

| What | Command |
| --- | --- |
| Stop the services, keep the data | `docker compose stop` (or `docker compose down`; the volumes stay) |
| Start them again | `docker compose up -d` |
| Free the memory of the Docker VM | `colima stop` |
| After a restart of the laptop | `colima start --cpu 4 --memory 8`, `docker compose up -d`, and Ollama (the app, or `ollama serve`) |

**Never run `docker compose down -v`:** `-v` deletes the volumes, that is, the book index and the chats.

## Add new books

1. Copy the new files into `library/books/`. Optional: set or correct a title in `library/catalog.toml` (step 4).
2. Update the index (the services must be running):

   ```bash
   uv run knowledge_assistant index
   ```

   It reads only the books that are new or changed, and it also removes from the index the books that are no longer in
   `library/books/`. The books that did not change are not read again, so this is much faster than the first run.
3. Check the result:

   ```bash
   uv run knowledge_assistant check
   ```

   The line about the book index shows the number of passages.

`serve` does not need a restart: it reads the same index on every question.

## Settings

The defaults work without any file. To change a setting, copy the example and edit it (`config.toml` is ignored by Git):

```bash
cp config.example.toml config.toml
uv run knowledge_assistant config
```

`config.example.toml` lists every setting with its default and a comment. The second command prints the settings in
effect. A setting can also be an environment variable, which wins over the file: `KA_<SECTION>__<NAME>`, for example
`KA_LLM__ANSWER_MODEL=qwen3.6:35b-a3b`. To leave a ZIM file out of the search, put its name in `[wiki] disabled`.

## Tracing (optional)

Langfuse shows every question as a trace: the search, the model call, the times and the tokens. It is six more containers
(about 2.2 GB of memory), so it is off by default:

```bash
docker compose --profile tracing up -d
```

Set `[tracing] enabled = true` in `config.toml` (or `KA_TRACING__ENABLED=true`) and open <http://localhost:3000>
(login `local@localhost.localdomain`, password `knowledge-assistant`; these exist on this laptop only).

## Other commands

`uv run knowledge_assistant --help` lists them all. The main ones: `search "..."` (the best 8 passages of the books and Wikipedia),
`zims` (the ZIM files and which are searched), `chats list|show|delete`, `ratings list|export`, `eval run|report|compare`
(the evals, see `evals/README.md`).

## Tests

```bash
uv run pytest -q
cd ui && npm test
```

The tests use fakes and need none of the setup above, except that the chat-store tests use the real Postgres of
`docker compose up -d` and are skipped when it is not running.

## Where to read

- `docs/release/v1.1.md`: the V1.1 acceptance report (online models): what was checked, the eval numbers, every criterion of epic 9, the limits, a retro.
- `docs/release/v1.md`: the V1 acceptance report: the release checks, the eval numbers, every story's criteria, the known limitations, a retro.
- `docs/handoff.md`: where the project stands, what earlier steps found. Start here when you continue the work.
- `docs/plan/README.md`: the 28 steps (0 to 27) and their status.
- `docs/lessons/`: one lesson for each step, in English (`NN-name.md`) and Ukrainian (`NN-name.uk.md`).
- `docs/architecture/adr/`: the decisions (runtime, models, index, reranker, Kiwix, pipeline, API, UI, store, tracing).
- `docs/product/`: the stories and the product description.
- `CLAUDE.md`: the rules for working on the project with Claude.

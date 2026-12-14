# Lesson 21: Setup and README

Plan step 21. Stories 8.1 (start from the README), 8.2 (configure in one place), 8.3 (check the setup) and 8.4 (stop and start without losing anything).

By the end of this lesson the README takes a clean clone to a working chat in ten steps, and `knowledge_assistant check` looks at every part of the setup (not only the three containers) and says in plain words what is missing and what to do. The README was followed on a real clean copy, and what that found is in the lesson.

Numbers were measured on this laptop on 2026-12-15 (macOS on Apple silicon, Colima, `ornith:35b`).

## Theory in short

**The problem.** The project works on this laptop because of things that are not in Git: 21 books, 13 ZIM files, two model folders, the Qdrant index, the chat database, an Ollama model, a built UI. A new laptop (or this one in a year) has none of them. "It works on my machine" is the state of a project whose setup lives only in the head of the person who did it. Setup is a part of the product: if it cannot be repeated from the text, the project cannot be handed over, and an interview answer about it is "I think I did this".

**Five kinds of state.** Each needs its own step, and knowing the kind tells you what to do when it is missing:
1. **Code and settings**: in Git. `git clone`, `uv sync`.
2. **Programs on the machine**: Ollama, a Docker runtime, uv, Node. Installed by hand, once.
3. **Big files that are not code**: the Ollama model, the embedding and reranker files, the books, the ZIM files. Downloaded or copied; far too big for Git; some are personal.
4. **Services with data**: Qdrant, Kiwix, Postgres. Started from `docker-compose.yml`; their data is in volumes.
5. **Derived state**: the book index (made from the books and the models), the chat tables (made from the migration files), the UI build (made from `ui/`). Never copied; always made by a command, and made again when its inputs change.

**A check, not a script.** Story 8.1 says "no wrapper scripts that hide what happens". A `setup.sh` would be shorter to read and worse to learn from: when it fails, you do not know which of the ten things failed. The choice here: the README lists the commands, one per step; and one command, `check`, **asks** the machine what is missing. The README says how to do each thing, `check` says whether it is done. They are two halves of one design: the documentation can be tested, and the test can point at the documentation.

**Running is not ready.** A container that is "Up" may still be starting or may have failed (lesson 1). The same holds for every check: it asks a real question. Qdrant must answer `/readyz`; the index check asks Qdrant how many passages the collection has; the schema check reads the table of applied migrations; Ollama must list the model we configured. A check that only tests "something listens on the port" says "ok" for a database that is empty.

**What we decided.** (1) No setup script and no download command: the README has the `curl` lines (a download command would hide the checksum and the URLs, which are what a reader must understand). (2) `check` is **read-only**: it never starts, downloads, migrates or builds. It says what to do. (3) One list of checks serves the command and the server's `/api/health`, so there is one definition of "healthy". (4) Optional parts (Langfuse) are checked only when they are turned on; a missing optional part is not an error.

## Theory in detail

### The nine checks (`checks.py`)

Each is a function `Settings -> CheckResult(name, ok, detail, hint)`. `detail` is what was found, `hint` is what to do, only on failure. They never raise: a failure is a result.

| Check | Asks | Fails when | The hint |
| --- | --- | --- | --- |
| `qdrant` | `GET /` and `/readyz` | no answer, another program, not ready | `docker compose up -d` |
| `kiwix` | its catalog feed, and counts the files in `library/zim` | no answer, no ZIM files, served count differs from the files on disk | restart it to pick up the files |
| `postgres` | connects with the configured login | no connection | `docker compose up -d` |
| `ollama` | `GET /api/tags` (its own API) | not running, or the answer model (and the keywords model, if one is set) not installed; `name` and `name:latest` are the same | `ollama pull <name>` for each missing one |
| `models` | the files our own code loads from `models/` (the list is the one in `embeddings/model.py` and `rerank/model.py`) | a file is missing; the embedding weights may be `model.safetensors` or `pytorch_model.bin` | the README step 3 |
| `books` | files `.pdf .epub .docx .txt` in `library/books` | none | put books there, then `index` |
| `index` | the passage count of the Qdrant collection | the collection is missing or empty, or Qdrant is down | `knowledge_assistant index` |
| `schema` | the migration files against the table `schema_migrations` (reads only) | some files are not applied | `knowledge_assistant chats migrate` |
| `ui` | `ui/dist/index.html` | not built | `cd ui && npm install && npm run build` |
| `tracing` | Langfuse `/api/public/health` | tracing is on and Langfuse does not answer; **not run at all** when tracing is off | `docker compose --profile tracing up -d` |

Three decisions in this list are worth saying.

**The index check counts, it does not compare.** It says "the index has 10,917 passages". It does not say the index is up to date with the books: that needs reading and hashing every book, which is what `index` does in a second run (it does only what changed). `check` stays fast (measured: 1.1 s for the whole command, Python start-up included, with everything up). If the books changed, `index` is the command, and it is cheap when nothing changed.

**The schema check does not migrate.** `serve` and `ask --save` apply pending migrations by themselves (lesson 16). The check only reads, because a command called `check` that changes the database is a surprise. It tells the reader the next command instead.

**Dependent checks fail loudly, not by skipping.** If Qdrant is down, the `index` check says "cannot ask Qdrant about the index" with the same hint, instead of being silent. A reader who fixes the first failure and runs `check` again sees the next one; each run moves forward.

### One definition of healthy

`GET /api/health` (lesson 17) had its own Ollama check next to `run_checks`. Now that `run_checks` has an Ollama check, the response listed it twice (found while following the README: the first `curl` of the health route showed `ollama` two times). The server's own copy was deleted: one list of checks, used by the command and the route.

### Following the README on a clean copy

A README that was never followed is a guess. The step was checked on a copy of the project made from the files Git would carry (tracked and new, none of the data), in a folder outside the repository, with:
- **its own compose project** (`docker compose -p ka_clean`) and an override file with other ports (16333, 18080, 15432), so that Ihor's running stack, with its index and chats, was never touched;
- **environment variables** for the other addresses (`KA_SERVICES__QDRANT_URL` and so on, which is what the settings section of the README describes) and a different port for `serve`;
- **real downloads** of the model files with the README's own `curl` loop, and the real checksum comparison of lesson 5;
- one book and one small ZIM file copied from the library, so the index and Kiwix had something to work on.

What it found:
1. **Colima shares only the home folder.** The throwaway copy was under `/tmp`; Kiwix started and restarted again and again, because the folder `library/zim` it mounts is empty inside the Colima VM. The container log says "Unable to add the ZIM file '*.zim'", which does not name the cause. Fixed in two places: the README says to keep the project in the home folder, and the Kiwix hint of `check` says to read `docker compose logs kiwix` and names this cause.
2. **The duplicated Ollama line** in `/api/health` (above).
3. **`check` run before anything is started** gave the right nine lines in the right order, each with a hint that was the next thing to do. Doing what the hints said, one after the other, gave nine `ok`.
4. The model-file commands of the README, copied word for word, worked, and the checksum matched.

### Stop and start (story 8.4)

Nothing needs a new feature, only the right words in the README. The data is in Docker volumes (`qdrant_storage`, `postgres_data`, and Langfuse's) and in the folders `library/` and `models/`. `docker compose stop` and `down` keep the volumes; only `down -v` deletes them (the compose file and the README both warn). `colima stop` frees the memory of the VM. After the laptop restarts, three things must be started by hand: Colima, `docker compose up -d`, Ollama (this happened after a power cut on 2026-12-14: none of them was running, the index and the chats were all there once they were started). Freeing the memory of the model in Ollama is Ollama's own business and was not measured here.

### Configuration (story 8.2)

Already true from step 0: `config.example.toml` lists every setting with its default, `config.toml` is ignored by Git, the defaults work with no file, and a test (`test_the_example_file_matches_the_defaults`) keeps the example and the code in step. The README now says how to use it. The ZIM files to leave out are `[wiki] disabled`, the models are `[ollama]`, the search is `[search]`.

## What the code does

- `checks.py`: `check_ollama`, `check_model_files`, `check_books`, `check_index`, `check_schema`, `check_ui`, `check_tracing` next to the three of lesson 1; `run_checks` returns them in the order of the table. The Kiwix hint names the home-folder cause.
- `api/app.py`: `/api/health` uses `run_checks` only; its own Ollama check is gone.
- `README.md`: requirements, ten setup steps, stop and start, settings, tracing, tests.
- Tests (`test_checks.py`, `test_cli.py`, `test_api.py`): 22 new, one removed (the API's own Ollama check, now tested in `test_checks.py`). Each check has a pass case and the failure cases, with fakes for the services (a tiny HTTP server for Ollama and Langfuse, the fake Qdrant, a throwaway Postgres database). The two tests that ran the whole list now point Ollama at a closed port too, because **a test that depends on whatever runs on the developer's laptop is not a test**: the first version of the "all checks fail" test passed or failed depending on whether Ollama was running.

## Measured on this laptop

- `check` on the real stack: nine `ok` lines. 734 Python tests pass (713 before; one removed, 22 added).
- The clean copy, step by step: `uv sync`; model files by the README's `curl` loops, 4.6 GB in about 8 minutes, the bge-m3 weights' SHA-256 equal to the published one; `chats migrate` applied three migrations; `npm install` and `npm run build` in a few seconds; `index` of one book (342 passages): 31.6 s (the model loads in 2.7 s, embedding takes 11.8 s); `check` 9 of 9 `ok`; `ask "how do I make water safe to drink?"`: 83 s in all (4.6 s to the first token of the thinking, 66 s of thinking, 3,467 tokens in the prompt), with a cited answer and the sources; `serve` answered `/api/health` and the page at `/`.
- After the run: the throwaway compose project, its two volumes, the copy of the project and the copied files were removed; Ihor's own nine containers, index and chats were untouched (`check` was `ok` on all nine again).

## What this does not do

- **It does not prove the book index matches the books.** It counts passages (see above).
- **It does not check the disk space, the memory or the macOS version.** The README says what is needed. A check that says "you have 12 GB of free memory, the model needs 22" would need to read the memory of the Mac and know what the model needs; both change with the model.
- **The clean run used one book and one ZIM file**, not the 21 books and the 13 ZIM files, and the answer model, Ollama and the Docker runtime of this laptop were already installed. Installing Homebrew packages, Ollama or Colima from nothing was not tried here; the README lists them but the commands for them were not run.
- **It was run on one machine.** A second laptop (the 16 GB one) cannot hold the default model, and was not tried.
- **The 4.6 GB of model files are fetched without a resume or a retry.** `curl -C -` would resume a broken download; the README does not mention it.

## Check

The tests, Python and UI:

```bash
uv run pytest -q
```

```bash
cd ui && npm test
```

On this laptop (the stack is running), every line must say `ok`:

```bash
uv run knowledge_assistant check
```

To see what a missing part looks like, without breaking anything, point one setting at an empty folder and read the line (`models` fails and tells you which files are missing and which README step has the commands):

```bash
KA_MODELS__DIR=/tmp/no-models uv run knowledge_assistant check
```

And to see the health route list the same checks (start `serve` in another terminal first, `uv run knowledge_assistant serve`):

```bash
curl -s http://127.0.0.1:8000/api/health | python3 -m json.tool | grep '"name"'
```

The names must be the nine of the table, each once. (Ihor's `serve` has the old code until it is restarted.)

To repeat the clean run, read the README from the top in a copy of the project in your home folder, using a separate compose project (`docker compose -p ka_clean up -d`) and other ports so as not to touch your own stack.

## Interview angle

**Q: How do you make a project reproducible?** List the kinds of state it has and give each a repeatable way to be made: code in version control, programs installed from a list, large files fetched from named URLs with a checksum, services from a compose file, derived data (indexes, tables, builds) made by a command that can be run again. Then test the list on a clean copy. A setup that was never run from nothing is a guess.

**Q: Why a health check and not only a setup script?** A script says what to do; a check says what is true now. The check is safe to run any time, tells you what is wrong after a reboot or a half-finished setup, and is also the test of the documentation: if the README is followed and `check` still fails, one of them is wrong.

**Q: What makes a good health check?** It asks a real question (a count, a version, a list of installed models), not "is the port open". It says what it found and what to do. It does not change anything. And it is independent: one failure does not hide the next.

**Q: Why is the check read-only even though migrating is one more line?** A command named "check" that writes surprises the user and cannot be run safely on a system you do not understand yet. The cost of being read-only is one more command in the hint.

**Q: How do you test a setup without touching your real data?** A separate project name for the containers, other ports, settings through environment variables, a copy of the project with none of the data, and a few real inputs. Then delete the copy and its volumes by the project's name. The rule that avoids a disaster: delete volumes only with the explicit `-p` of the throwaway project.

**Q: What did following the README find that reading it did not?** The Docker runtime on a Mac shares only the home folder with its VM; outside it a bind mount is empty and the container fails with an error that does not say why. No amount of reading the compose file shows that.

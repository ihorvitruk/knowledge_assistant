# Lesson 0: Project skeleton

Plan step 0. Stories: 8.2. ADR: 0012.

By the end of this lesson `uv run knowledge_assistant --version` prints a version and the settings load from a
`config.toml` file, or from defaults when there is none.

## Theory in short

What is done here and what for. The details follow in the next part.

**The problem.** A project that runs only "on my laptop" cannot be run by anyone else, or by you on a clean clone a
year from now. It needs four things written down and committed: a Python version, packages at exact versions, a way to
start it, and settings.

**Packaging.** `pyproject.toml` is the one file where the project describes itself: its name, the Python it needs, its
dependencies and the command it installs (`knowledge_assistant`). The code lives in `src/knowledge_assistant/`
("`src` layout"), so tests can only use the *installed* package, as a user would.

**uv** is one tool for Python, the virtual environment, packages and the lock file. `uv run` runs a command inside the
environment without activating anything. `pyproject.toml` says what we *want* (`>=2.5`); `uv.lock` says what we *got*
(`2.14.4`) and is committed, so everyone installs the same versions.

**Typed settings.** Values the code needs but must not hard-code (where the library is, which model to call) are fields of
a typed class with defaults, so the program works with no file at all. The order, strongest first: environment variables
`KA_...`, then `config.toml`, then the defaults. A wrong type or an unknown key stops the program **at start** with a
message that names the key (*fail fast*). The real `config.toml` is ignored by Git; `config.example.toml` is committed.

**The command-line tool** is a plain function with `argparse`. `main(argv)` takes a list and returns an exit code, so
tests call it directly; `run()` only hands the code to the operating system. Later steps add subcommands.

**Mistakes to avoid:** a dependency range with no lock file (a new release changes your build); code next to
`pyproject.toml` (tests pass on code that is not packaged right); settings read from a plain dictionary (a typo silently
gives `None`); finding a bad setting only when it is first used.

## Theory in detail

### The problem: "it works on my machine"

A Python project is more than its code. It also needs a Python version, a set of packages at exact
versions, a way to start it, and settings. If any of these is only "on my laptop", nobody else, and
nobody on a clean clone a year from now, can run it. The skeleton makes all four explicit and committed.

### Packaging: `pyproject.toml`

`pyproject.toml` is the one file where a Python project describes itself: its name, version, the
Python it needs, its dependencies, and the commands it installs. It replaced the older `setup.py` and
`requirements.txt` split ([packaging guide](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/)).

Three parts matter here:

- `[project]`: name, version, `requires-python`, `dependencies`.
- `[project.scripts]`: a line like `knowledge_assistant = "knowledge_assistant.cli:run"` tells the
  installer to create a command `knowledge_assistant` that calls the function `run` in that module.
  The command has the same long name as the package on purpose: no abbreviation to decode.
- `[build-system]`: what builds the package. We use `hatchling`, a small and common choice.

### The `src` layout

Code lives in `src/knowledge_assistant/`, not next to `pyproject.toml`. The folder `src/` keeps tests
from importing the code by accident from the current directory: they must use the installed package,
the same way a user would. A package is a folder with `__init__.py`.

### uv

[uv](https://docs.astral.sh/uv/) is one tool for what used to take several: it installs Python itself,
creates the virtual environment in `.venv/`, installs packages, writes a lock file, and runs commands.

- `uv sync` makes `.venv/` match `pyproject.toml` and `uv.lock`.
- `uv run knowledge_assistant` runs a command inside that environment, syncing first if needed. Nobody has to "activate"
  anything.
- `uv.lock` records the exact version of every package, including the ones our packages pull in. It is
  committed, so a clean clone gets the same versions. `pyproject.toml` says what we want (`>=2.5`);
  `uv.lock` says what we got (`2.14.4`).
- `.python-version` pins which Python uv uses.

A virtual environment is a folder with its own Python and its own packages, so this project's packages
do not mix with the rest of the laptop.

### Typed settings

Settings are values the code needs but should not hard-code: where the library is, which model to call,
which address Ollama listens on. Two common mistakes: reading a plain dictionary where a typo in a key
silently gives `None`, and failing late, deep inside a request.

A typed settings class fixes both. We use [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/):

- Every setting is a field with a type and a default, so the defaults work with no file at all
  (story 8.2).
- The values are read from `config.toml` if it exists. TOML is a plain, readable file format that
  Python reads with the standard `tomllib`.
- A value of the wrong type, or a key that does not exist, makes the program stop at start with a clear
  message, not in the middle of an answer. We turn on `extra="forbid"` so a typo such as `modle` is an
  error and not silently ignored.
- Environment variables with the prefix `KA_` override the file. That is handy for one-off runs and
  for tests.

The order, strongest first: environment variables, then `config.toml`, then the defaults in the code.

The real `config.toml` is ignored by Git, because it holds one person's choices. `config.example.toml`
is committed: it lists every setting with its default, so a new person copies it and edits what they
need.

### The command-line tool

`knowledge_assistant` is a normal Python function that reads `sys.argv`. We use the standard library's `argparse`: no
extra package and nothing hidden. The work is in `main(argv)`, which takes its arguments as a list and
returns an exit code, so tests call it directly; `run()` only hands that code to the operating system. Subcommands (`knowledge_assistant check`, `knowledge_assistant index`, ...) are added by later steps.

## Plan for the code

1. Tests first: the version, the defaults, a value from the file, a bad value, an unknown key.
2. `pyproject.toml`, the `src` layout and the settings class.
3. `knowledge_assistant --version` and `knowledge_assistant config`, which prints the settings in effect.
4. `config.example.toml` and the `.gitignore` entries.

## Check

Run these in the project folder, one after another.

```bash
uv run knowledge_assistant --version
```

Prints `knowledge_assistant 0.1.0`.

```bash
uv run knowledge_assistant config
```

Prints every setting with its default value, because there is no `config.toml` yet.

```bash
cp config.example.toml config.toml
```

Now there is a real config file. Open `config.toml`, change `answer_model` to `"gemma4:31b"` and run:

```bash
uv run knowledge_assistant config
```

The new value shows. An environment variable wins over the file:

```bash
KA_OLLAMA__ANSWER_MODEL=from-env uv run knowledge_assistant config
```

Now make a typo in `config.toml`, for example `answer_modle`, and run `config` again: it stops with a
message that names the key. Fix the typo, or remove the file to go back to the defaults:

```bash
rm config.toml
```

## Interview angle

**What does a lock file give you that a requirements range does not?**

A range such as `pydantic-settings>=2.5` says which versions are allowed. The lock file (`uv.lock`)
records the exact version of every package that was really installed, including the packages our
packages depend on, with their hashes. Everyone who installs from it, a teammate, CI or QA, gets the
same set, so a new release published yesterday cannot make CI differ from a laptop. In CI the install
runs as `uv sync --locked`, which fails if the lock is out of date instead of quietly changing it.
Updating versions stays a deliberate act (`uv lock --upgrade`) whose change in the lock file is reviewed.

**Why a `src` layout?**

The question is about where the code folder sits. Flat layout: `knowledge_assistant/` next to
`pyproject.toml` and `tests/`. `src` layout: `src/knowledge_assistant/`.

In the flat layout, running a test from the project root finds the code in the current folder, whether
or not the package is installed. A mistake in the packaging, such as a file missing from the package or
a wrong script entry, stays hidden until a user installs it and it breaks. In the `src` layout the code
is not on the path unless it is installed, so tests exercise the installed package, the same thing a
user gets. As a side effect the root holds only project files: config, docs, tests, library.

**Why fail at start on a bad setting instead of when the setting is first used?**

This is "fail fast". Take a typo in the model name. If it is read only when the answer is written, the
program has already spent the search time, the user waits, and the error appears far from its cause,
maybe only for a rare path that runs hours after the start. Worse, a typo in a key can be ignored
quietly and the default used, so the program runs with a setting nobody chose. Checking everything at
start gives one clear message that names the key, before any work is done and before any state is
half-changed. Whether Ollama is reachable is a different question: that is a check of the outside world,
and `knowledge_assistant check` (step 1) does it. Here we check only that the settings themselves are valid.

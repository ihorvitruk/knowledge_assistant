"""Setup checks: is each service running, and does it answer like itself?

A running container is not the same as a ready service, so every check asks
the service a real question and says in plain words what it found.
"""

import json
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import psycopg

from knowledge_assistant.chats.migrate import MigrationError, read_migrations
from knowledge_assistant.config import Settings

TIMEOUT_SECONDS = 3
START_HINT = "start the services with: docker compose up -d"
KIWIX_HINT = (
    f"{START_HINT}; if kiwix keeps restarting, read: docker compose logs kiwix "
    "(it cannot see the ZIM files when the project is outside your home folder: Colima shares only that)"
)
OLLAMA_HINT = "start Ollama: open the Ollama app, or run: ollama serve"
BOOK_SUFFIXES = (".pdf", ".epub", ".docx", ".txt")
# The files our own code loads from the models folder (embeddings/model.py, rerank/model.py). The embedding
# model's weights may be either file.
EMBEDDING_FILES = ("config.json", "tokenizer.json", "sparse_linear.pt")
EMBEDDING_WEIGHTS = ("model.safetensors", "pytorch_model.bin")
RERANKER_FILES = ("config.json", "tokenizer.json", "model.safetensors")
MODEL_FILES_HINT = "download them as the README says (step 3, 'Get the model files for our own code')"


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    detail: str  # what was found, or why it failed
    hint: str = ""  # what to do; only for a failed check


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as response:
        return response.read()


def _no_answer(url: str, error: Exception) -> str:
    reason = error.reason if isinstance(error, urllib.error.URLError) else error
    return f"no answer at {url}: {reason}"


def check_qdrant(settings: Settings) -> CheckResult:
    base = settings.services.qdrant_url.rstrip("/")
    try:
        info = json.loads(_get(f"{base}/"))
    except (OSError, ValueError) as error:
        return CheckResult("qdrant", False, _no_answer(base, error), START_HINT)

    if not isinstance(info, dict) or "qdrant" not in str(info.get("title", "")).lower():
        return CheckResult("qdrant", False, f"{base} answers, but it is not Qdrant", START_HINT)

    try:
        _get(f"{base}/readyz")
    except urllib.error.HTTPError as error:
        return CheckResult(
            "qdrant", False, f"Qdrant at {base} is not ready (HTTP {error.code})", START_HINT
        )
    except OSError as error:
        return CheckResult("qdrant", False, _no_answer(base, error), START_HINT)

    return CheckResult("qdrant", True, f"Qdrant {info.get('version', '?')} ready at {base}")


def check_kiwix(settings: Settings) -> CheckResult:
    base = settings.services.kiwix_url.rstrip("/")
    try:
        feed = ET.fromstring(_get(f"{base}/catalog/v2/entries?count=1"))
    except (OSError, ET.ParseError) as error:
        return CheckResult("kiwix", False, _no_answer(base, error), KIWIX_HINT)

    served = next(
        (int(element.text) for element in feed.iter() if element.tag.endswith("totalResults")),
        None,
    )
    if served is None:
        return CheckResult("kiwix", False, f"{base} answers, but not like kiwix-serve", START_HINT)

    zim_dir = settings.library.zim_dir
    on_disk = len(list(zim_dir.glob("*.zim")))

    if on_disk == 0:
        return CheckResult(
            "kiwix", False, f"no ZIM files in {zim_dir}", f"put ZIM files in {zim_dir}"
        )
    if served != on_disk:
        return CheckResult(
            "kiwix",
            False,
            f"kiwix-serve serves {served} ZIM files, but {zim_dir} holds {on_disk}",
            "restart it to pick up the files: docker compose restart kiwix",
        )
    return CheckResult("kiwix", True, f"{served} ZIM files served at {base}")


def check_postgres(settings: Settings) -> CheckResult:
    services = settings.services
    target = f"{services.postgres_host}:{services.postgres_port}"
    try:
        with psycopg.connect(
            host=services.postgres_host,
            port=services.postgres_port,
            user=services.postgres_user,
            password=services.postgres_password.get_secret_value(),
            dbname=services.postgres_database,
            connect_timeout=TIMEOUT_SECONDS,
        ) as connection:
            row = connection.execute("SELECT current_setting('server_version')").fetchone()
    except psycopg.Error as error:
        reason = str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__
        return CheckResult("postgres", False, f"cannot connect to {target}: {reason}", START_HINT)

    return CheckResult("postgres", True, f"PostgreSQL {row[0]} at {target}")


def _ollama_root(settings: Settings) -> str:
    return settings.ollama.base_url.rstrip("/").removesuffix("/v1")


def check_ollama(settings: Settings) -> CheckResult:
    """Ollama runs, and every model the configuration names is installed."""
    root = _ollama_root(settings)
    try:
        installed = {model["name"] for model in json.loads(_get(f"{root}/api/tags")).get("models", [])}
    except (OSError, ValueError, AttributeError, KeyError, TypeError) as error:
        return CheckResult("ollama", False, _no_answer(root, error), OLLAMA_HINT)

    llm = settings.llm
    wanted = []  # the models of the roles that Ollama serves; a role on another provider is that provider's check
    if llm.provider == "ollama":
        wanted.append(llm.answer_model)
    if llm.keywords_provider_name == "ollama" and llm.keywords_model_name not in wanted:
        wanted.append(llm.keywords_model_name)
    # "name" and "name:latest" are the same model.
    missing = [name for name in wanted if name not in installed and f"{name}:latest" not in installed]
    if missing:
        pulls = "; ".join(f"ollama pull {name}" for name in missing)
        return CheckResult("ollama", False, f"Ollama runs at {root}, but {', '.join(missing)} is not installed", pulls)
    if not wanted:
        return CheckResult("ollama", True, f"Ollama at {root} runs (no role is set to use it)")
    return CheckResult("ollama", True, f"Ollama at {root} has {', '.join(wanted)}")


GEMINI_KEY_HINT = (
    "create a key at https://aistudio.google.com/apikey and put it in secrets.toml (copy secrets.example.toml) as "
    '[gemini] api_key = "...", or set KA_GEMINI__API_KEY; the README has the steps'
)
OPTIONAL_GEMINI_NOTE = "to turn it on, put a key in secrets.toml: see the README, 'Online models'"
GEMINI_TIMEOUT_SECONDS = 10


def check_gemini(settings: Settings) -> CheckResult:
    """Google AI Studio: no key, a key it refuses, or a key it accepts. The key never appears in the result.

    Gemini is optional: while no role uses it, no key, no network or a busy Google is a note, not a failure
    (the local model works without it). When `[llm]` names it, every one of those fails.
    """
    llm = settings.llm
    needed = "gemini" in (llm.provider, llm.keywords_provider_name)
    gemini = settings.gemini
    key = gemini.api_key.get_secret_value().strip() if gemini.api_key is not None else ""

    def problem(detail: str, hint: str) -> CheckResult:
        if needed:
            return CheckResult("gemini", False, detail, hint)
        # an `ok` line prints no hint, so the optional note carries the way to fix it
        return CheckResult("gemini", True, f"{detail} (optional: nothing uses Gemini now; {OPTIONAL_GEMINI_NOTE})")

    if not key:
        return problem("no Gemini key, so the online model is off", GEMINI_KEY_HINT)

    base = gemini.base_url.rstrip("/")
    request = urllib.request.Request(f"{base}/models", headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(request, timeout=GEMINI_TIMEOUT_SECONDS) as response:
            body = json.loads(response.read())
    except urllib.error.HTTPError as error:
        if error.code in (400, 401, 403):
            return CheckResult("gemini", False, f"Google AI Studio refused the key ({error.code})", GEMINI_KEY_HINT)
        return problem(f"Google AI Studio answered {error.code}, so the key is not verified", "try again in a minute")
    except (OSError, ValueError) as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        return problem(f"no answer from Google AI Studio ({reason}), so the key is not verified", "check the internet connection")

    listed = body.get("data", []) if isinstance(body, dict) else []
    names = {str(item.get("id", "")).removeprefix("models/") for item in listed if isinstance(item, dict)}
    # as the Ollama check does: a role set to Gemini must name a model Google lists (a typo would fail at the first question)
    wanted = []
    if llm.provider == "gemini":
        wanted.append(llm.answer_model)
    if llm.keywords_provider_name == "gemini" and llm.keywords_model_name not in wanted:
        wanted.append(llm.keywords_model_name)
    missing = [name for name in wanted if name not in names]
    if missing:
        return CheckResult(
            "gemini", False, f"Google AI Studio accepted the key, but lists no model {', '.join(missing)}",
            "set [llm] answer_model (or keywords_model) to a model Google lists; the chat's model picker shows them",
        )
    return CheckResult("gemini", True, f"Google AI Studio accepted the key ({len(names)} models listed, online: questions sent to it leave this computer)")


def _missing_files(folder, names, weights=()) -> list[str]:
    missing = [name for name in names if not (folder / name).is_file()]
    if weights and not any((folder / name).is_file() for name in weights):
        missing.append(" or ".join(weights))
    return missing


def check_model_files(settings: Settings) -> CheckResult:
    """The embedding model and the reranker are in the models folder (our own code loads them; they are not in Git)."""
    models = settings.models
    folders = (
        ("embedding model", models.dir / models.embedding, EMBEDDING_FILES, EMBEDDING_WEIGHTS),
        ("reranker", models.dir / models.reranker, RERANKER_FILES, ()),
    )
    problems = []
    for label, folder, names, weights in folders:
        missing = _missing_files(folder, names, weights)
        if missing:
            problems.append(f"{label} {folder} lacks {', '.join(missing)}")
    if problems:
        return CheckResult("models", False, "; ".join(problems), MODEL_FILES_HINT)
    return CheckResult("models", True, f"{models.embedding} and {models.reranker} are in {models.dir}")


def check_books(settings: Settings) -> CheckResult:
    """The books folder holds at least one book we can read."""
    books_dir = settings.library.books_dir
    count = sum(1 for path in books_dir.rglob("*") if path.suffix.lower() in BOOK_SUFFIXES) if books_dir.is_dir() else 0
    if count == 0:
        return CheckResult(
            "books", False, f"no books ({', '.join(BOOK_SUFFIXES)}) in {books_dir}", f"put your books in {books_dir}, then run: knowledge_assistant index"
        )
    return CheckResult("books", True, f"{count} book files in {books_dir}")


def check_index(settings: Settings) -> CheckResult:
    """The book index exists in Qdrant and holds passages. Asks Qdrant, so it needs Qdrant to run."""
    from knowledge_assistant.index.qdrant import Qdrant, QdrantError

    name = settings.index.collection
    try:
        count = Qdrant(settings.services.qdrant_url, name, timeout=TIMEOUT_SECONDS).count()
    except QdrantError as error:
        return CheckResult("index", False, f"cannot ask Qdrant about the index '{name}': {str(error).splitlines()[0]}", START_HINT)
    if count == 0:
        return CheckResult("index", False, f"the book index '{name}' is empty or missing", "build it with: uv run knowledge_assistant index")
    return CheckResult("index", True, f"{count} passages in the index '{name}'")


def check_schema(settings: Settings) -> CheckResult:
    """The chat database has every migration of this copy of the code. Only reads: `chats migrate` applies them."""
    services = settings.services
    try:
        migrations = read_migrations(settings.chats.migrations_dir)
    except MigrationError as error:
        return CheckResult("schema", False, str(error), "run the commands from the project root folder")
    try:
        with psycopg.connect(
            host=services.postgres_host,
            port=services.postgres_port,
            user=services.postgres_user,
            password=services.postgres_password.get_secret_value(),
            dbname=services.postgres_database,
            connect_timeout=TIMEOUT_SECONDS,
        ) as connection:
            exists = connection.execute("SELECT to_regclass('schema_migrations')").fetchone()[0]
            applied = {row[0] for row in connection.execute("SELECT version FROM schema_migrations")} if exists else set()
    except psycopg.Error as error:
        reason = str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__
        return CheckResult("schema", False, f"cannot read the chat database: {reason}", START_HINT)

    pending = [migration.name for migration in migrations if migration.version not in applied]
    if pending:
        return CheckResult(
            "schema", False, f"{len(pending)} of {len(migrations)} migrations are not applied: {', '.join(pending)}", "apply them with: uv run knowledge_assistant chats migrate"
        )
    return CheckResult("schema", True, f"{len(migrations)} migrations applied")


def check_ui(settings: Settings) -> CheckResult:
    """The chat page is built (`ui/dist/`), so `serve` can show it."""
    page = settings.api.ui_dir / "index.html"
    if not page.is_file():
        return CheckResult("ui", False, f"the chat page is not built: {page} does not exist", "build it with: cd ui && npm install && npm run build")
    return CheckResult("ui", True, f"the chat page is built in {settings.api.ui_dir}")


def check_tracing(settings: Settings) -> CheckResult | None:
    """Langfuse answers, but only when tracing is turned on (it is optional)."""
    if not settings.tracing.enabled:
        return None
    base = settings.tracing.url.rstrip("/")
    try:
        info = json.loads(_get(f"{base}/api/public/health"))
    except (OSError, ValueError) as error:
        return CheckResult("tracing", False, _no_answer(base, error), "start it with: docker compose --profile tracing up -d")
    return CheckResult("tracing", True, f"Langfuse {info.get('version', '?')} ready at {base}")


def run_checks(settings: Settings) -> list[CheckResult]:
    results = [
        check_qdrant(settings),
        check_kiwix(settings),
        check_postgres(settings),
        check_ollama(settings),
        check_gemini(settings),
        check_model_files(settings),
        check_books(settings),
        check_index(settings),
        check_schema(settings),
        check_ui(settings),
    ]
    tracing = check_tracing(settings)
    return results + [tracing] if tracing else results

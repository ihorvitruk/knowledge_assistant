"""Typed settings for the whole project.

Where a value comes from, strongest first:

1. environment variables, for example `KA_LLM__ANSWER_MODEL=gemma4:31b`
2. `config.toml` in the current folder, if it exists
3. the defaults written in this file

A wrong type or an unknown key is an error at start, never silently ignored.
"""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

CONFIG_FILE = "config.toml"
SECRETS_FILE = "secrets.toml"  # the keys of the online providers; Git ignores it (step 24)


class Section(BaseModel):
    """One `[section]` of the config file. Unknown keys are an error."""

    model_config = ConfigDict(extra="forbid")


class LibrarySettings(Section):
    books_dir: Path = Path("library/books")
    zim_dir: Path = Path("library/zim")
    catalog: Path = Path("library/catalog.toml")  # titles and authors written by hand
    catalog_auto: Path = Path("library/catalog.auto.json")  # titles the program found out itself


class PassageSettings(Section):
    """How a book is cut into passages (ADR 0004). Starting values: the search eval tunes them."""

    target_tokens: int = Field(400, gt=0)  # a passage is closed before it would pass this size
    overlap_tokens: int = Field(50, ge=0)  # the end of one passage is repeated at the start of the next
    min_tokens: int = Field(100, ge=0)  # a shorter tail is joined to the passage before it

    @model_validator(mode="after")
    def overlap_is_smaller_than_the_target(self) -> "PassageSettings":
        if self.overlap_tokens >= self.target_tokens:
            raise ValueError("overlap_tokens must be smaller than target_tokens")
        return self


class ModelsSettings(Section):
    """Where the model files for our own code live. They are large and not in Git."""

    dir: Path = Path("models")
    embedding: str = "bge-m3"
    device: Literal["auto", "mps", "cpu"] = "auto"  # auto uses the Apple GPU when there is one
    batch_size: int = Field(16, gt=0)  # texts embedded together
    max_length: int = Field(1024, gt=0)  # tokens; a longer text is cut (bge-m3 allows 8192)
    reranker: str = "bge-reranker-v2-m3"  # the folder of the reranker in `dir` (ADR 0005)
    rerank_max_length: int = Field(512, gt=0)  # tokens of the question and the passage together; the passage is cut


class IndexSettings(Section):
    """The book index in Qdrant (ADR 0004)."""

    collection: str = "books"  # the Qdrant collection that holds the passages of the books
    group_size: int = Field(64, gt=0)  # passages embedded and stored together; a stop loses at most one group


class SearchSettings(Section):
    """How a question finds passages (ADR 0004, ADR 0005). Starting values: the search eval tunes them."""

    candidates: int = Field(30, gt=0)  # passages taken from each of the two searches, before they are fused
    top: int = Field(8, gt=0)  # passages that are returned
    rrf_k: int = Field(60, gt=0)  # the constant of the rank fusion: a larger one favours lower ranks more

    @model_validator(mode="after")
    def the_top_fits_in_the_candidates(self) -> "SearchSettings":
        if self.top > 2 * self.candidates:
            raise ValueError("top cannot be more than twice the candidates: the fusion has no more passages")
        return self


class WikiSettings(Section):
    """Wikipedia and the other ZIM files, through kiwix-serve (ADR 0006). Starting values: the eval tunes them."""

    articles_per_zim: int = Field(3, gt=0)  # the top articles of each ZIM that are fetched and cut into passages
    passages: int = Field(30, gt=0)  # the best passages that are kept, to go to the reranker
    passages_per_article: int = Field(20, gt=0)  # passages of one article that are embedded; the rest are left out
    max_embedded: int = Field(150, gt=0)  # passages of all articles together that are embedded (about 50 a second)
    disabled: list[str] = Field(default_factory=list)  # ZIM files not to search: their name, with or without the date


class ServicesSettings(Section):
    """Where the services from docker-compose.yml listen.

    The defaults match docker-compose.yml, and a test keeps them in step.
    The Postgres login is for the local database only: the port is published
    on 127.0.0.1, so it is not reachable from the network.
    """

    qdrant_url: str = "http://localhost:6333"
    kiwix_url: str = "http://localhost:8080"
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "knowledge_assistant"
    postgres_password: SecretStr = SecretStr("knowledge_assistant")
    postgres_database: str = "knowledge_assistant"


PROVIDERS = ("ollama", "gemini")  # the model providers the code knows (ADR 0013)
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"  # Google AI Studio, OpenAI-compatible


class OllamaSettings(Section):
    """The Ollama provider: where it listens. The models it runs are named in `[llm]`."""

    base_url: str = "http://localhost:11434/v1"
    # How long to wait for the model without a single byte arriving. Answers are not
    # limited in length or total time (the brief), so this only catches a hung server.
    timeout_seconds: float = 600.0

    @model_validator(mode="before")
    @classmethod
    def the_models_moved_to_llm(cls, data):
        if isinstance(data, dict):
            for key in ("answer_model", "keywords_model"):
                if key in data:
                    raise ValueError(f"{key} moved to the [llm] section (ADR 0013): put it there, as {key} = ...")
        return data


class GeminiSettings(Section):
    """The Gemini provider (Google AI Studio). The key is never written in `config.toml`: it goes in `secrets.toml` or `KA_GEMINI__API_KEY`."""

    base_url: str = GEMINI_BASE_URL
    api_key: SecretStr | None = None
    timeout_seconds: float = 120.0
    models_cache: Path = Path("library/models-cache.json")  # the model list kept between runs (a cache; safe to delete)
    models_cache_hours: float = 24.0
    # The least time between two requests, so a long run (the evals) stays under the free tier's requests per minute; 0 = no pacing.
    min_seconds_between_requests: float = Field(0.0, ge=0)


class LLMSettings(Section):
    """Which provider and model write the answer and the keywords (ADR 0013). A model is named by provider and model."""

    provider: str = "ollama"
    answer_model: str = "ornith:35b"
    # The provider and model that turn a question into search keywords; None is the answer's. Another one can be smaller and faster
    # (step 15: the keywords call is most of the search time).
    keywords_provider: str | None = None
    keywords_model: str | None = None

    @model_validator(mode="after")
    def the_providers_are_known(self) -> "LLMSettings":
        for name in (self.provider, self.keywords_provider):
            if name is not None and name not in PROVIDERS:
                raise ValueError(f"unknown provider '{name}'; the providers are: {', '.join(PROVIDERS)}")
        if self.keywords_provider not in (None, self.provider) and not self.keywords_model:
            raise ValueError(f"keywords_provider is '{self.keywords_provider}': name its keywords_model too")
        return self

    @property
    def keywords_provider_name(self) -> str:
        return self.keywords_provider or self.provider

    @property
    def keywords_model_name(self) -> str:
        return self.keywords_model or self.answer_model


class EvalSettings(Section):
    """The eval runner (plan step 13, epic 6): where the set and the runs are, and the judge."""

    questions_dir: Path = Path("evals/questions")
    runs_dir: Path = Path("evals/runs")  # one folder per run; not in Git
    baseline_dir: Path = Path("evals/baseline")  # the accepted run that later runs are gated against; in Git
    judge_cases: Path = Path("evals/judge-cases.toml")  # cases graded by hand, to check the judge
    models_dir: Path = Path("evals/models")  # the model comparison of step 15: speed, memory, keywords; in Git
    depth: int = Field(20, gt=0)  # passages the search is measured on; the model still reads `search.top`
    judge_backend: Literal["openai", "claude-cli"] = "claude-cli"  # an OpenAI-compatible server, or `claude -p`
    judge_model: str = "sonnet"  # the model that grades the answers (for claude-cli: sonnet, opus, or a full name)
    judge_provider: str | None = None  # backend "openai": a configured provider (ollama, gemini) to ask, with its key; None uses `judge_base_url`
    judge_base_url: str | None = None  # backend "openai": the server; None is Ollama's `base_url`
    judge_api_key_env: str | None = None  # the environment variable that holds the judge server's key, if it needs one
    judge_thinking: str | None = "none"  # the judge's reasoning level; None leaves the model's default


class TracingSettings(Section):
    """Tracing to a local Langfuse (ADR 0011, step 14). Off by default; `docker compose --profile tracing up -d` starts it.

    The keys are the ones docker-compose.yml creates for the local project; a test keeps them in step.
    """

    enabled: bool = False
    url: str = "http://localhost:3000"
    public_key: str = "pk-lf-local"
    secret_key: SecretStr = SecretStr("sk-lf-local")


class ChatsSettings(Section):
    """The chat store in Postgres (ADR 0010, step 16). The login and the address are in `services`."""

    migrations_dir: Path = Path("migrations")  # numbered SQL files, applied in order the first time the store is opened
    title_characters: int = Field(60, gt=0)  # a chat is named after its first question, cut to this many characters


LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


class ApiSettings(Section):
    """The HTTP API of `knowledge_assistant serve` (ADR 0008, step 17). It has no login, so it listens on this laptop only."""

    host: str = "127.0.0.1"
    port: int = Field(8000, ge=1, le=65535)
    ui_dir: Path = Path("ui/dist")  # the built chat UI (step 18: `npm run build` in ui/); not in Git
    rating_guide: Path = Path("docs/rating-guide.md")  # shown next to the rating buttons (step 20, story 5.3)

    @model_validator(mode="after")
    def host_is_this_laptop(self) -> "ApiSettings":
        if self.host not in LOOPBACK_HOSTS:
            raise ValueError(f"host must be one of {', '.join(LOOPBACK_HOSTS)}: the API has no login, so it is never opened to the network")
        return self


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="KA_",
        env_nested_delimiter="__",
        toml_file=CONFIG_FILE,
        extra="forbid",
    )

    library: LibrarySettings = Field(default_factory=LibrarySettings)
    ollama: OllamaSettings = Field(default_factory=OllamaSettings)
    gemini: GeminiSettings = Field(default_factory=GeminiSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    passages: PassageSettings = Field(default_factory=PassageSettings)
    models: ModelsSettings = Field(default_factory=ModelsSettings)
    index: IndexSettings = Field(default_factory=IndexSettings)
    search: SearchSettings = Field(default_factory=SearchSettings)
    wiki: WikiSettings = Field(default_factory=WikiSettings)
    services: ServicesSettings = Field(default_factory=ServicesSettings)
    eval: EvalSettings = Field(default_factory=EvalSettings)
    tracing: TracingSettings = Field(default_factory=TracingSettings)
    chats: ChatsSettings = Field(default_factory=ChatsSettings)
    api: ApiSettings = Field(default_factory=ApiSettings)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # The order of this tuple is the order of priority.
        # The keys file comes before config.toml, so a key there is never hidden by an older value in config.toml.
        return (
            init_settings,
            env_settings,
            TomlConfigSettingsSource(settings_cls, toml_file=SECRETS_FILE),
            TomlConfigSettingsSource(settings_cls),
        )


def load_settings() -> Settings:
    """Read the settings; raises pydantic's ValidationError if they are not valid."""
    return Settings()

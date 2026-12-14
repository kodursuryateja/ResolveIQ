"""ResolveIQ application configuration.

All values are environment-driven so the same image runs locally (SQLite) and in
production (PostgreSQL).  Secrets are never exposed through the API; see
``app.routers.integrations`` for the redacted status view.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("RESOLVEIQ_DATA_DIR", BASE_DIR / "data")).resolve()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- application ----
    app_name: str = "ResolveIQ"
    environment: str = "development"
    debug: bool = True
    api_prefix: str = "/api"
    log_level: str = "INFO"

    # ---- security ----
    secret_key: str = "dev-only-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 720
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080"
    rate_limit_per_minute: int = 240
    seed_demo_users: bool = True
    # Seeding demo accounts in production requires this second explicit opt-in.
    allow_demo_seeding_in_production: bool = False
    # Demo passwords are printed once at startup in development only.
    demo_password: str = "ResolveIQ!2026"

    # ---- database ----
    database_url: str = f"sqlite:///{(DATA_DIR / 'resolveiq.db').as_posix()}"
    sql_echo: bool = False
    # Alembic runs on startup: creates a fresh schema or upgrades an existing one.
    run_migrations_on_startup: bool = True

    # ---- LLM (Google Gemini) ----
    gemini_api_key: str = ""
    # The lite model answers structured workflow prompts in a few seconds. The
    # 3 Flash preview repeatedly returned 504 DEADLINE_EXCEEDED (and exhausts a
    # 20-request/day free-tier quota), so it is only a last-resort fallback.
    llm_model: str = "gemini-3.5-flash-lite"
    llm_fallback_model: str = "gemini-3-flash-preview"
    llm_embedding_model: str = "gemini-embedding-001"
    llm_temperature: float = 0.2
    llm_max_output_tokens: int = 4096
    # A 60s deadline lets one stalled model call block an agent node for a full
    # minute; with three retries that is minutes per node. The working fallback
    # answers in seconds, so fail over fast instead of waiting out the deadline.
    llm_timeout_seconds: float = 30.0
    # Once a model stalls on its deadline it is skipped for this long so the
    # remaining agent nodes go straight to the fallback instead of re-stalling.
    llm_timeout_cooldown_seconds: float = 120.0
    llm_max_retries: int = 2
    # Free-tier projects allow ~15 generate requests per minute.  The client
    # spaces calls only when configured to, or after the provider returns 429.
    llm_min_interval_seconds: float = 0.0
    llm_rate_limit_interval_seconds: float = 4.5
    llm_retry_max_sleep_seconds: float = 30.0
    # Hard budget per investigation: no unbounded model spending.
    llm_max_calls_per_investigation: int = 26
    llm_token_budget_per_investigation: int = 160_000
    # Offline mode is opt-in and every artefact it produces is labelled
    # "deterministic-fallback" so it can never be mistaken for model output.
    allow_deterministic_fallback: bool = True

    # ---- agent workflow ----
    max_workflow_steps: int = 40
    max_replans: int = 2
    max_tool_retries: int = 2
    tool_timeout_seconds: float = 12.0
    workflow_thread_prefix: str = "resolveiq"

    # ---- RAG ----
    # ``auto`` prefers Chroma and falls back to SQLite cosine.  ``sqlite-cosine``
    # skips Chroma entirely: chunks and embeddings already live in the relational
    # database, which keeps memory low and needs no persistent disk (Render free).
    knowledge_backend: str = "auto"
    chroma_dir: str = str(DATA_DIR / "chroma")
    knowledge_collection: str = "enterprise_knowledge"
    chunk_size: int = 900
    chunk_overlap: int = 140
    retrieval_top_k: int = 5
    retrieval_min_score: float = 0.12
    max_upload_bytes: int = 8 * 1024 * 1024
    allowed_upload_types: str = ".pdf,.txt,.md,.markdown,.docx"

    # ---- external tools ----
    # Only these hosts may ever be probed by the HTTP health tool (SSRF guard).
    allowlisted_hosts: str = (
        "httpbin.org,api.github.com,www.google.com,status.github.com,example.com,"
        "localhost,127.0.0.1"
    )
    github_token: str = ""
    github_repo: str = ""  # owner/repo
    github_api_base: str = "https://api.github.com"
    enable_live_network: bool = True
    default_probe_url: str = "https://httpbin.org/status/200"

    # ---- workflow checkpoints & execution ----
    checkpoint_db: str = str(DATA_DIR / "checkpoints.sqlite")
    # ``auto`` uses PostgreSQL whenever DATABASE_URL is PostgreSQL and SQLite
    # otherwise.  PostgreSQL checkpoints survive container restarts and are
    # required on ephemeral cloud filesystems (Render).  Set ``sqlite`` to keep
    # an existing local stack on its SQLite checkpoint file.
    checkpoint_backend: str = "auto"
    # Connections borrowed by the LangGraph checkpointer.  A small pool keeps
    # Neon connection usage bounded; the saver serialises writes internally.
    checkpoint_pool_size: int = 4
    # SQLite checkpoints are safe for concurrent threads when each worker owns
    # its own connection and waits on the file lock instead of failing fast.
    checkpoint_busy_timeout_ms: int = 30_000
    # Bounded in-process worker pool.  Each worker builds its own LangGraph
    # checkpointer, so independent investigations run concurrently.  Raise this
    # only after moving the checkpointer to PostgreSQL (see BUILD_STATUS.md).
    max_concurrent_workflows: int = 4

    # ---- evaluation ----
    evaluation_enabled: bool = True

    @field_validator("database_url", mode="after")
    @classmethod
    def _use_psycopg_driver(cls, value: str) -> str:
        """Accept a plain Neon/libpq URL and select the installed psycopg 3 driver.

        Neon's dashboard copies ``postgresql://...``.  SQLAlchemy would resolve
        that to psycopg2, which this image does not ship, so normalise it here.
        """
        value = value.strip()
        if value.startswith("postgres://"):
            return "postgresql+psycopg://" + value[len("postgres://") :]
        if value.startswith("postgresql://"):
            return "postgresql+psycopg://" + value[len("postgresql://") :]
        return value

    @property
    def cors_origins(self) -> list[str]:
        origins = [o.strip() for o in self.allowed_origins.split(",") if o.strip()]
        # Render injects the live service URL; include it so the same blueprint
        # works when the service name has to fall back to resolveiq-ai.
        public_url = os.getenv("RENDER_EXTERNAL_URL", "").strip()
        if public_url and public_url not in origins:
            origins.append(public_url)
        return origins

    @property
    def allowed_hosts(self) -> list[str]:
        return [h.strip().lower() for h in self.allowlisted_hosts.split(",") if h.strip()]

    @property
    def allowed_suffixes(self) -> set[str]:
        return {s.strip().lower() for s in self.allowed_upload_types.split(",") if s.strip()}

    @property
    def github_configured(self) -> bool:
        return bool(self.github_token and self.github_repo and "/" in self.github_repo)

    @property
    def llm_configured(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}


@lru_cache
def get_settings() -> Settings:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return Settings()


settings = get_settings()

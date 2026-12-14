"""Application settings, loaded from environment variables (and an optional .env file)."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class RetrievalConfiguration(BaseSettings):
    """One supported combination of embedding model, quantization and the vector index that serves it.

    Changing the embedding model or quantization of an index re-embeds/rebuilds it, so each alternative is a
    separate Atlas index that an operator creates; clients can only choose from this server-defined list.
    """

    id: str
    label: str
    index_name: str
    embedding_model: str
    quantization: str = "none"
    requires_reindex: bool = False
    requires_reembedding: bool = False
    description: str = ""


class Settings(BaseSettings):
    # .env is looked up next to pyproject.toml, so the app works from any working directory.
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    # --- MongoDB Atlas ---
    mongodb_uri: str = Field(min_length=1)
    # A separate default from the Java backend's database so the two never write to the same collections.
    mongodb_database: str = "research_intelligence_py"
    atlas_vector_search_index: str = "chunk_vector_index"
    atlas_search_index: str = "chunk_text_index"
    # Informational label for the default configuration. The model actually used is the one in the Atlas index.
    embedding_model: str = "voyage-4"
    rerank_model: str = "rerank-2.5"
    # The Atlas docs show the automated-embedding query as a plain string in code samples but describe it as
    # "query.text" in prose. Flip this if your deployment expects {"text": "..."}.
    atlas_vector_query_as_object: bool = False
    # Extra retrieval configurations (V5) as a JSON list; each needs its own Atlas vector index.
    extra_retrieval_configurations: str = ""

    # --- LLM ---
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    # --- HTTP / security ---
    app_env: str = "development"
    cors_allowed_origins: str = "http://localhost:5173"
    # jwt (default) validates bearer tokens; dev authenticates every request as one seeded user (local only).
    auth_mode: Literal["jwt", "dev"] = "jwt"
    dev_user_id: str = "user-001"
    seed_dev_data: bool = False
    jwt_issuer_uri: str = ""
    jwt_jwks_uri: str = ""
    jwt_audience: str = ""

    # --- ingestion ---
    file_storage_dir: Path = PROJECT_ROOT / "data" / "uploads"
    max_upload_bytes: int = 25 * 1024 * 1024
    chunk_size: int = 500
    chunk_overlap: int = 75
    ingestion_workers: int = 2
    ingestion_queue_size: int = 50
    readiness_poll_interval_seconds: float = 20.0
    readiness_timeout_seconds: float = 900.0

    # --- retrieval ---
    default_candidate_count: int = 30
    default_final_result_count: int = 5
    max_candidate_count: int = 1000
    num_candidates_multiplier: int = 10
    vector_weight: float = 1.0
    text_weight: float = 1.0
    index_check_ttl_seconds: float = 30.0

    log_format: Literal["plain", "json"] = "plain"

    @model_validator(mode="after")
    def _validate(self) -> "Settings":
        if not 0 <= self.chunk_overlap < self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be >= 0 and < CHUNK_SIZE")
        if self.default_final_result_count > self.default_candidate_count:
            raise ValueError("DEFAULT_FINAL_RESULT_COUNT cannot exceed DEFAULT_CANDIDATE_COUNT")
        if self.auth_mode == "dev" and self.app_env.lower() in {"prod", "production"}:
            raise ValueError("AUTH_MODE=dev must never be enabled when APP_ENV is production")
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]

    @property
    def retrieval_configurations(self) -> list[RetrievalConfiguration]:
        default = RetrievalConfiguration(
            id="default",
            label=f"{self.embedding_model}, full precision",
            index_name=self.atlas_vector_search_index,
            embedding_model=self.embedding_model,
            description="The index defined in atlas/chunk_vector_index.json.",
        )
        extras = json.loads(self.extra_retrieval_configurations) if self.extra_retrieval_configurations else []
        return [default, *(RetrievalConfiguration(**e) for e in extras)]

    @property
    def default_configuration(self) -> RetrievalConfiguration:
        return self.retrieval_configurations[0]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # required fields come from the environment

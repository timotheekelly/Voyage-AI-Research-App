"""Application settings, loaded from environment variables (and an optional .env file)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    # .env is looked up next to pyproject.toml, so the app works from any working directory.
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    # --- MongoDB Atlas ---
    mongodb_uri: str = Field(min_length=1)
    mongodb_database: str = "research_intelligence_py"
    atlas_vector_search_index: str = "chunk_vector_index"
    # The Atlas automated-embedding overview shows the query as a plain string, while the $vectorSearch reference
    # defines `query` as {"text": "..."}. Set this to true if your deployment expects the object form.
    atlas_vector_query_as_object: bool = False

    # --- LLM ---
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    # --- HTTP ---
    cors_allowed_origins: str = "http://localhost:5173"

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
    retrieval_limit: int = 5  # passages passed to the LLM
    vector_num_candidates: int = 100  # nearest neighbours Atlas considers before returning the best retrieval_limit

    log_format: Literal["plain", "json"] = "plain"

    @model_validator(mode="after")
    def _validate(self) -> "Settings":
        if not 0 <= self.chunk_overlap < self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be >= 0 and < CHUNK_SIZE")
        return self

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # required fields come from the environment

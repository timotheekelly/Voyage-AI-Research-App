from enum import StrEnum

from pydantic import Field

from app.schemas.base import RequestModel


class RetrievalStrategy(StrEnum):
    VECTOR = "vector"
    TEXT = "text"
    HYBRID = "hybrid"


class YearRange(RequestModel):
    min: int | None = None
    max: int | None = None


class Filters(RequestModel):
    """Metadata filters (V4+). Every field is optional; absent fields apply no restriction."""

    publication_year: YearRange | None = None
    document_types: list[str] | None = None
    tags: list[str] | None = None

    def is_empty(self) -> bool:
        year = self.publication_year
        return (year is None or (year.min is None and year.max is None)) and not self.document_types and not self.tags


class Reranking(RequestModel):
    """Reranking settings (V3+). Counts fall back to configured defaults when omitted."""

    enabled: bool
    candidate_count: int | None = Field(default=None, ge=1, le=1000)
    final_result_count: int | None = Field(default=None, ge=1, le=1000)


class Optimization(RequestModel):
    """V5 settings. Values must match an entry from GET /api/v5/retrieval/configurations."""

    embedding_configuration: str | None = None
    quantization: str | None = None
    diagnostics_enabled: bool | None = None

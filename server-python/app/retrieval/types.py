from dataclasses import dataclass

from bson import ObjectId

from app.schemas.retrieval import Filters, RetrievalStrategy


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    """One passage returned by Atlas, with the score of the last ranking stage that ran (RRF or rerank)."""

    chunk_id: ObjectId
    document_id: ObjectId
    workspace_id: ObjectId
    content: str
    page_number: int | None
    section_title: str | None
    score: float | None


@dataclass(frozen=True, slots=True)
class RetrievalQuery:
    """A fully-resolved retrieval request.

    workspace_ids are already authorized and are applied INSIDE the Atlas query. candidate_count bounds how many
    passages the first stage (and $rerank) may return; final_count is how many are kept.
    """

    question: str
    workspace_ids: list[ObjectId]
    strategy: RetrievalStrategy
    rerank: bool
    filters: Filters | None
    candidate_count: int
    final_count: int
    vector_index: str


@dataclass(frozen=True, slots=True)
class RetrievalOutcome:
    """candidate_count is how many passages Atlas actually returned before the final cut (not the requested count)."""

    passages: list[RetrievedChunk]
    candidate_count: int
    strategy: RetrievalStrategy
    reranking_enabled: bool
    retrieval_ms: int

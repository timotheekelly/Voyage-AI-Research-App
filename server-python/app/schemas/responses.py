from datetime import datetime

from app.models.conversation import ChatMessage, Conversation, MessageRole, StoredCitation
from app.models.document import ProcessingStatus, ResearchDocument
from app.models.workspace import ResearchWorkspace
from app.schemas.base import ResponseModel
from app.schemas.retrieval import RetrievalStrategy

EXCERPT_LENGTH = 300


class Citation(ResponseModel):
    """A reference to an actual retrieved chunk. `reference` matches the [n] marker in the answer text."""

    reference: int
    document_id: str
    chunk_id: str
    title: str
    page_number: int | None = None
    section_title: str | None = None
    passage: str
    excerpt: str
    score: float | None = None

    @classmethod
    def from_stored(cls, c: StoredCitation) -> "Citation":
        excerpt = c.passage if len(c.passage) <= EXCERPT_LENGTH else c.passage[: EXCERPT_LENGTH - 1].rstrip() + "…"
        return cls(
            reference=c.reference,
            document_id=str(c.document_id),
            chunk_id=str(c.chunk_id),
            title=c.title,
            page_number=c.page_number,
            section_title=c.section_title,
            passage=c.passage,
            excerpt=excerpt,
            score=c.score,
        )


class RetrievalInfo(ResponseModel):
    """What retrieval actually did. Counts are the numbers really returned, not the numbers requested."""

    strategy: RetrievalStrategy
    reranking_enabled: bool
    candidate_count: int
    final_result_count: int


class DiagnosticsInfo(ResponseModel):
    """V5 diagnostics. Every value is measured (time.perf_counter), never estimated; unmeasured values are omitted.

    Latencies are application-observed wall-clock times, not isolated Atlas execution times. retrieval_latency_ms
    covers the whole aggregation round trip including any $rerank stage, which Atlas runs inside the same command,
    so reranking latency is not separately measurable and is omitted.
    """

    retrieval_latency_ms: int | None = None
    reranking_latency_ms: int | None = None
    generation_latency_ms: int | None = None
    total_latency_ms: int | None = None
    candidate_count: int | None = None
    final_passage_count: int | None = None
    strategy: str | None = None


class ChatResponse(ResponseModel):
    conversation_id: str
    answer: str
    citations: list[Citation]
    retrieval: RetrievalInfo
    diagnostics: DiagnosticsInfo | None = None


class WorkspaceResponse(ResponseModel):
    id: str
    name: str
    description: str | None = None
    owner_id: str
    member_ids: list[str]
    created_at: datetime

    @classmethod
    def from_model(cls, w: ResearchWorkspace) -> "WorkspaceResponse":
        return cls(
            id=str(w.id),
            name=w.name,
            description=w.description,
            owner_id=w.owner_id,
            member_ids=w.member_ids,
            created_at=w.created_at,
        )


class DocumentResponse(ResponseModel):
    id: str
    workspace_id: str
    title: str
    filename: str
    content_type: str
    author: str | None = None
    publication_year: int | None = None
    source: str | None = None
    document_type: str
    tags: list[str]
    processing_status: ProcessingStatus
    failure_reason: str | None = None
    size_bytes: int
    page_count: int | None = None
    chunk_count: int | None = None
    uploaded_at: datetime

    @classmethod
    def from_model(cls, d: ResearchDocument) -> "DocumentResponse":
        m = d.metadata
        return cls(
            id=str(d.id),
            workspace_id=str(d.workspace_id),
            title=d.title,
            filename=d.filename,
            content_type=d.content_type,
            author=m.author,
            publication_year=m.publication_year,
            source=m.source,
            document_type=m.document_type,
            tags=m.tags,
            processing_status=d.processing_status,
            failure_reason=d.failure_reason,
            size_bytes=d.size_bytes,
            page_count=d.page_count,
            chunk_count=d.chunk_count,
            uploaded_at=d.uploaded_at,
        )


class MessageResponse(ResponseModel):
    id: str
    role: MessageRole
    content: str
    citations: list[Citation]
    created_at: datetime

    @classmethod
    def from_model(cls, m: ChatMessage) -> "MessageResponse":
        return cls(
            id=str(m.id),
            role=m.role,
            content=m.content,
            citations=[Citation.from_stored(c) for c in m.citations],
            created_at=m.created_at,
        )


class ConversationResponse(ResponseModel):
    """`messages` is omitted from list responses."""

    id: str
    workspace_id: str | None = None
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[MessageResponse] | None = None

    @classmethod
    def summary(cls, c: Conversation) -> "ConversationResponse":
        return cls(
            id=str(c.id),
            workspace_id=str(c.workspace_id) if c.workspace_id else None,
            title=c.title,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )

    @classmethod
    def with_messages(cls, c: Conversation, messages: list[ChatMessage]) -> "ConversationResponse":
        base = cls.summary(c)
        base.messages = [MessageResponse.from_model(m) for m in messages]
        return base


class RetrievalOptionsResponse(ResponseModel):
    """Filter values that exist in the caller's accessible workspaces."""

    document_types: list[str]
    tags: list[str]


class RetrievalConfigurationResponse(ResponseModel):
    id: str
    label: str
    embedding_model: str
    quantization: str
    requires_reindex: bool
    requires_reembedding: bool
    available: bool
    unavailable_reason: str | None = None
    description: str


class EvaluationCaseResult(ResponseModel):
    question: str
    retrieved_chunk_ids: list[str]
    retrieved_document_ids: list[str]
    recall_at_k: float | None = None
    reciprocal_rank: float | None = None
    latency_ms: float | None = None
    error: str | None = None


class EvaluationAggregate(ResponseModel):
    evaluated_cases: int
    failed_cases: int
    mean_recall_at_k: float | None = None
    mrr: float | None = None
    average_latency_ms: float | None = None
    p95_latency_ms: float | None = None


class EvaluationCaseOut(ResponseModel):
    question: str
    expected_document_ids: list[str]
    expected_chunk_ids: list[str]


class EvaluationConfigOut(ResponseModel):
    strategy: str
    reranking: dict | None = None
    filters: dict | None = None
    embedding_configuration: str
    k: int


class EvaluationResponse(ResponseModel):
    id: str
    name: str
    created_by: str
    workspace_id: str
    status: str
    configuration: EvaluationConfigOut
    cases: list[EvaluationCaseOut]
    results: list[EvaluationCaseResult]
    aggregate: EvaluationAggregate | None = None
    failure_reason: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None

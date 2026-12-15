from datetime import datetime

from app.models.conversation import ChatMessage, Conversation, MessageRole, StoredCitation
from app.models.document import ProcessingStatus, ResearchDocument
from app.schemas.base import ResponseModel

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


class ChatResponse(ResponseModel):
    conversation_id: str
    answer: str
    citations: list[Citation]


class WorkspaceResponse(ResponseModel):
    """The single implicit research library."""

    id: str
    name: str
    created_at: datetime


class DocumentResponse(ResponseModel):
    id: str
    workspace_id: str
    title: str
    filename: str
    content_type: str
    author: str | None = None
    publication_year: int | None = None
    source: str | None = None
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
    workspace_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[MessageResponse] | None = None

    @classmethod
    def summary(cls, c: Conversation) -> "ConversationResponse":
        return cls(
            id=str(c.id),
            workspace_id=str(c.workspace_id),
            title=c.title,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )

    @classmethod
    def with_messages(cls, c: Conversation, messages: list[ChatMessage]) -> "ConversationResponse":
        base = cls.summary(c)
        base.messages = [MessageResponse.from_model(m) for m in messages]
        return base

from typing import Annotated

from pydantic import AfterValidator, Field

from app.schemas.base import RequestModel
from app.schemas.retrieval import Filters, Optimization, Reranking, RetrievalStrategy


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


Question = Annotated[str, Field(max_length=4000), AfterValidator(_not_blank)]
Name = Annotated[str, Field(max_length=120), AfterValidator(_not_blank)]


class ChatV1Request(RequestModel):
    question: Question
    workspace_id: str
    conversation_id: str | None = None


class ChatV2Request(RequestModel):
    question: Question
    workspace_id: str
    conversation_id: str | None = None
    retrieval_strategy: RetrievalStrategy | None = None


class ChatV3Request(ChatV2Request):
    reranking: Reranking | None = None


class ChatV4Request(RequestModel):
    """workspaceId is optional in V4: when omitted, retrieval spans every workspace the caller belongs to."""

    question: Question
    workspace_id: str | None = None
    conversation_id: str | None = None
    retrieval_strategy: RetrievalStrategy | None = None
    reranking: Reranking | None = None
    filters: Filters | None = None


class ChatV5Request(ChatV4Request):
    optimization: Optimization | None = None


class CreateWorkspaceRequest(RequestModel):
    name: Name
    description: str | None = Field(default=None, max_length=500)


class CreateConversationRequest(RequestModel):
    workspace_id: str
    title: str | None = Field(default=None, max_length=200)


class EvaluationCase(RequestModel):
    question: Question
    expected_document_ids: list[str] | None = None
    expected_chunk_ids: list[str] | None = None


class EvaluationRequest(RequestModel):
    """An evaluation dataset plus the retrieval settings under test. K is the final result count."""

    name: Annotated[str, Field(max_length=200), AfterValidator(_not_blank)]
    workspace_id: str
    retrieval_strategy: RetrievalStrategy | None = None
    reranking: Reranking | None = None
    filters: Filters | None = None
    embedding_configuration: str | None = None
    cases: Annotated[list[EvaluationCase], Field(min_length=1, max_length=200)]

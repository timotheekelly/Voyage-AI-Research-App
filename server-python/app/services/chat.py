import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from bson import ObjectId

from app.errors import ApiException
from app.generation.citations import resolve_citations
from app.generation.llm import AnswerGenerator
from app.repositories.documents import DocumentRepository
from app.retrieval.types import RetrievalOutcome
from app.schemas.responses import ChatResponse, Citation, DiagnosticsInfo, RetrievalInfo
from app.services.conversations import ConversationService
from app.services.workspaces import WorkspaceService

INSUFFICIENT_CONTEXT = (
    "I couldn't find anything in the documents available to you that answers this question, so I can't answer it reliably."
)


@dataclass(frozen=True, slots=True)
class ChatRequest:
    user_id: str
    question: str
    workspace_id: str | None
    conversation_id: str | None
    allow_all_workspaces: bool = False
    diagnostics: bool = False


Retrieve = Callable[[list[ObjectId]], Awaitable[RetrievalOutcome]]


class ChatService:
    """Chat orchestration shared by all five API versions.

    Authorize -> retrieve (version-specific, supplied by the route) -> generate -> verify citations -> persist.
    Nothing is persisted and no answer is invented if a step fails.
    """

    def __init__(
        self,
        workspaces: WorkspaceService,
        conversations: ConversationService,
        documents: DocumentRepository,
        generator: AnswerGenerator,
    ):
        self._workspaces, self._conversations = workspaces, conversations
        self._documents, self._generator = documents, generator

    async def chat(self, req: ChatRequest, retrieve: Retrieve) -> ChatResponse:
        started = time.perf_counter()
        scope = await self._workspaces.resolve_scope(
            req.user_id, req.workspace_id, allow_all_accessible=req.allow_all_workspaces
        )
        conversation = None
        if req.conversation_id:
            conversation = await self._conversations.require_owned(req.user_id, req.conversation_id)
            if req.workspace_id and conversation.workspace_id and str(conversation.workspace_id) != req.workspace_id:
                raise ApiException.bad_request("This conversation belongs to a different workspace.")

        outcome = await retrieve(scope)

        generation_ms: int | None = None
        if not outcome.passages:
            answer, citations = INSUFFICIENT_CONTEXT, []  # nothing retrieved: a fixed notice, not a model answer
        else:
            titles = {
                d.id: d.title for d in await self._documents.find_many(list({p.document_id for p in outcome.passages}))
            }
            gen_started = time.perf_counter()
            raw = await self._generator.generate(req.question, outcome.passages, titles)
            generation_ms = round((time.perf_counter() - gen_started) * 1000)
            resolved = resolve_citations(raw, outcome.passages, titles)
            answer, citations = resolved.text, resolved.citations

        workspace_for_conversation = conversation.workspace_id if conversation else (scope[0] if len(scope) == 1 else None)
        saved = await self._conversations.save_exchange(
            req.user_id, conversation, workspace_for_conversation, req.question, answer, citations
        )

        info = RetrievalInfo(
            strategy=outcome.strategy,
            reranking_enabled=outcome.reranking_enabled,
            candidate_count=outcome.candidate_count,
            final_result_count=len(outcome.passages),
        )
        diagnostics = None
        if req.diagnostics:
            diagnostics = DiagnosticsInfo(
                retrieval_latency_ms=outcome.retrieval_ms,
                generation_latency_ms=generation_ms,
                total_latency_ms=round((time.perf_counter() - started) * 1000),
                candidate_count=outcome.candidate_count,
                final_passage_count=len(outcome.passages),
                strategy=outcome.strategy.value,
            )
        return ChatResponse(
            conversation_id=str(saved.id),
            answer=answer,
            citations=[Citation.from_stored(c) for c in citations],
            retrieval=info,
            diagnostics=diagnostics,
        )

from app.generation.citations import resolve_citations
from app.generation.llm import AnswerGenerator
from app.repositories.documents import DocumentRepository
from app.retrieval.vector_search import VectorSearch
from app.schemas.responses import ChatResponse, Citation
from app.services.conversations import ConversationService

INSUFFICIENT_CONTEXT = (
    "I couldn't find anything in the documents in your library that answers this question, so I can't answer it reliably."
)


class ChatService:
    """Retrieve -> generate -> verify citations -> persist. Nothing is saved and no answer is invented if a step fails."""

    def __init__(
        self,
        search: VectorSearch,
        conversations: ConversationService,
        documents: DocumentRepository,
        generator: AnswerGenerator,
    ):
        self._search, self._conversations = search, conversations
        self._documents, self._generator = documents, generator

    async def chat(self, question: str, conversation_id: str | None) -> ChatResponse:
        conversation = await self._conversations.get(conversation_id) if conversation_id else None

        passages = await self._search.search(question)

        if not passages:
            answer, citations = INSUFFICIENT_CONTEXT, []  # nothing retrieved: a fixed notice, not a model answer
        else:
            titles = {d.id: d.title for d in await self._documents.find_many(list({p.document_id for p in passages}))}
            raw = await self._generator.generate(question, passages, titles)
            # The model only writes [n] markers; the document, page and passage come from the retrieved chunks.
            resolved = resolve_citations(raw, passages, titles)
            answer, citations = resolved.text, resolved.citations

        saved = await self._conversations.save_exchange(conversation, question, answer, citations)
        return ChatResponse(
            conversation_id=str(saved.id), answer=answer, citations=[Citation.from_stored(c) for c in citations]
        )

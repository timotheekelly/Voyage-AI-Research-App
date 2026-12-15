from datetime import UTC, datetime, timedelta

from bson import ObjectId

from app.errors import ApiException
from app.models.conversation import ChatMessage, Conversation, MessageRole, StoredCitation
from app.models.ids import parse_object_id
from app.models.workspace import DEFAULT_WORKSPACE_ID
from app.repositories.conversations import ConversationRepository
from app.schemas.requests import CreateConversationRequest


class ConversationService:
    def __init__(self, conversations: ConversationRepository):
        self._conversations = conversations

    async def create(self, request: CreateConversationRequest) -> Conversation:
        now = datetime.now(UTC)
        conversation = Conversation(
            ObjectId(), DEFAULT_WORKSPACE_ID, (request.title or "").strip() or "New conversation", now, now
        )
        await self._conversations.insert(conversation)
        return conversation

    async def list_conversations(self) -> list[Conversation]:
        return await self._conversations.list_all()

    async def get(self, conversation_id: str) -> Conversation:
        conversation = await self._conversations.find(parse_object_id(conversation_id, "Conversation"))
        if conversation is None:
            raise ApiException.not_found("Conversation")
        return conversation

    async def messages_of(self, conversation_id: ObjectId) -> list[ChatMessage]:
        return await self._conversations.messages_of(conversation_id)

    async def delete(self, conversation_id: str) -> None:
        conversation = await self.get(conversation_id)
        await self._conversations.delete(conversation.id)

    async def save_exchange(
        self, existing: Conversation | None, question: str, answer: str, citations: list[StoredCitation]
    ) -> Conversation:
        """Persist one question/answer pair, creating the conversation on first use."""
        now = datetime.now(UTC)
        if existing is None:
            conversation = Conversation(ObjectId(), DEFAULT_WORKSPACE_ID, _title_from(question), now, now)
            await self._conversations.insert(conversation)
        else:
            conversation = existing
            conversation.updated_at = now
            await self._conversations.touch(conversation.id, now)
        await self._conversations.add_messages(
            [
                ChatMessage(ObjectId(), conversation.id, MessageRole.USER, question, now),
                ChatMessage(
                    ObjectId(), conversation.id, MessageRole.ASSISTANT, answer, now + timedelta(milliseconds=1), citations
                ),
            ]
        )
        return conversation


def _title_from(question: str) -> str:
    q = " ".join(question.split())
    return q if len(q) <= 60 else q[:57] + "..."

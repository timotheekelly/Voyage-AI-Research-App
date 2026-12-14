from datetime import UTC, datetime, timedelta

from bson import ObjectId

from app.errors import ApiException
from app.models.conversation import ChatMessage, Conversation, MessageRole, StoredCitation
from app.models.ids import parse_object_id
from app.repositories.conversations import ConversationRepository
from app.schemas.requests import CreateConversationRequest
from app.services.workspaces import WorkspaceService


class ConversationService:
    def __init__(self, conversations: ConversationRepository, workspaces: WorkspaceService):
        self._conversations, self._workspaces = conversations, workspaces

    async def create(self, user_id: str, request: CreateConversationRequest) -> Conversation:
        workspace = await self._workspaces.require_member(request.workspace_id, user_id)
        now = datetime.now(UTC)
        conversation = Conversation(
            ObjectId(), workspace.id, user_id, (request.title or "").strip() or "New conversation", now, now
        )
        await self._conversations.insert(conversation)
        return conversation

    async def list_conversations(self, user_id: str, workspace_id: str | None) -> list[Conversation]:
        if not workspace_id:
            return await self._conversations.list_for_user(user_id)
        workspace = await self._workspaces.require_member(workspace_id, user_id)
        return await self._conversations.list_for_user(user_id, workspace.id)

    async def require_owned(self, user_id: str, conversation_id: str) -> Conversation:
        """Conversations are private to the user who created them."""
        conversation = await self._conversations.find(parse_object_id(conversation_id, "Conversation"))
        if conversation is None:
            raise ApiException.not_found("Conversation")
        if conversation.user_id != user_id:
            raise ApiException.forbidden("You do not have access to this conversation.")
        return conversation

    async def messages_of(self, conversation_id: ObjectId) -> list[ChatMessage]:
        return await self._conversations.messages_of(conversation_id)

    async def delete(self, user_id: str, conversation_id: str) -> None:
        conversation = await self.require_owned(user_id, conversation_id)
        await self._conversations.delete(conversation.id)

    async def save_exchange(
        self,
        user_id: str,
        existing: Conversation | None,
        workspace_id: ObjectId | None,
        question: str,
        answer: str,
        citations: list[StoredCitation],
    ) -> Conversation:
        """Persist one question/answer pair, creating the conversation on first use."""
        now = datetime.now(UTC)
        if existing is None:
            conversation = Conversation(ObjectId(), workspace_id, user_id, _title_from(question), now, now)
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

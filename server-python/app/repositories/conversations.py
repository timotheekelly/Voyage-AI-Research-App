from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.database import CHAT_MESSAGES, CONVERSATIONS
from app.models.conversation import ChatMessage, Conversation


class ConversationRepository:
    def __init__(self, db: AsyncDatabase):
        self._conversations = db[CONVERSATIONS]
        self._messages = db[CHAT_MESSAGES]

    async def insert(self, conversation: Conversation) -> None:
        await self._conversations.insert_one(conversation.to_mongo())

    async def find(self, conversation_id: ObjectId) -> Conversation | None:
        raw = await self._conversations.find_one({"_id": conversation_id})
        return Conversation.from_mongo(raw) if raw else None

    async def list_for_user(self, user_id: str, workspace_id: ObjectId | None = None) -> list[Conversation]:
        query: dict = {"user_id": user_id}
        if workspace_id is not None:
            query["workspace_id"] = workspace_id
        cursor = self._conversations.find(query).sort("updated_at", -1)
        return [Conversation.from_mongo(d) async for d in cursor]

    async def touch(self, conversation_id: ObjectId, updated_at) -> None:
        await self._conversations.update_one({"_id": conversation_id}, {"$set": {"updated_at": updated_at}})

    async def add_messages(self, messages: list[ChatMessage]) -> None:
        await self._messages.insert_many([m.to_mongo() for m in messages])

    async def messages_of(self, conversation_id: ObjectId) -> list[ChatMessage]:
        cursor = self._messages.find({"conversation_id": conversation_id}).sort("created_at", 1)
        return [ChatMessage.from_mongo(d) async for d in cursor]

    async def delete(self, conversation_id: ObjectId) -> None:
        await self._messages.delete_many({"conversation_id": conversation_id})
        await self._conversations.delete_one({"_id": conversation_id})

"""MongoDB client lifecycle, collection names, and the ordinary (non-Atlas) indexes."""

from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings

WORKSPACES = "workspaces"
DOCUMENTS = "documents"
CHUNKS = "document_chunks"
CONVERSATIONS = "conversations"
CHAT_MESSAGES = "chat_messages"
EVALUATIONS = "retrieval_evaluations"


def create_client(settings: Settings) -> AsyncMongoClient:
    """One client for the whole process (it owns the connection pool). Datetimes come back timezone-aware (UTC)."""
    return AsyncMongoClient(settings.mongodb_uri, tz_aware=True)


async def ensure_indexes(db: AsyncDatabase) -> None:
    """Ordinary MongoDB indexes. The Atlas Search / Vector Search indexes are created separately (see README)."""
    await db[WORKSPACES].create_index([("member_ids", ASCENDING)])
    await db[WORKSPACES].create_index([("owner_id", ASCENDING)])
    await db[DOCUMENTS].create_index([("workspace_id", ASCENDING), ("uploaded_at", DESCENDING)])
    await db[DOCUMENTS].create_index([("processing_status", ASCENDING)])
    await db[CHUNKS].create_index([("document_id", ASCENDING), ("chunk_index", ASCENDING)], unique=True)
    await db[CONVERSATIONS].create_index([("user_id", ASCENDING), ("updated_at", DESCENDING)])
    await db[CHAT_MESSAGES].create_index([("conversation_id", ASCENDING), ("created_at", ASCENDING)])
    await db[EVALUATIONS].create_index([("created_by", ASCENDING), ("created_at", DESCENDING)])

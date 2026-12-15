"""MongoDB client lifecycle, collection names, and the ordinary (non-Atlas) indexes."""

import certifi
from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings

DOCUMENTS = "documents"
CHUNKS = "document_chunks"
CONVERSATIONS = "conversations"
CHAT_MESSAGES = "chat_messages"


def tls_options(uri: str) -> dict:
    """Trust the certifi CA bundle for Atlas (TLS) connections.

    Python builds from python.org on macOS do not use the system keychain, which fails with "unable to get local
    issuer certificate". Passing any TLS option turns TLS on, so plain local URIs (e.g. a test container) are left alone.
    """
    if uri.startswith("mongodb+srv://") or "tls=true" in uri.lower() or "ssl=true" in uri.lower():
        return {"tlsCAFile": certifi.where()}
    return {}


def create_client(settings: Settings) -> AsyncMongoClient:
    """One client for the whole process (it owns the connection pool). Datetimes come back timezone-aware (UTC)."""
    return AsyncMongoClient(settings.mongodb_uri, tz_aware=True, **tls_options(settings.mongodb_uri))


async def ensure_indexes(db: AsyncDatabase) -> None:
    """Ordinary MongoDB indexes. The Atlas Vector Search index is created separately (see README)."""
    await db[DOCUMENTS].create_index([("uploaded_at", DESCENDING)])
    await db[DOCUMENTS].create_index([("processing_status", ASCENDING)])
    await db[CHUNKS].create_index([("document_id", ASCENDING), ("chunk_index", ASCENDING)], unique=True)
    await db[CONVERSATIONS].create_index([("updated_at", DESCENDING)])
    await db[CHAT_MESSAGES].create_index([("conversation_id", ASCENDING), ("created_at", ASCENDING)])

"""MongoDB client lifecycle, collection names, and the ordinary (non-Atlas) indexes."""

import certifi
from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.config import Settings

WORKSPACES = "workspaces"
DOCUMENTS = "documents"
CHUNKS = "document_chunks"
CONVERSATIONS = "conversations"
CHAT_MESSAGES = "chat_messages"
EVALUATIONS = "retrieval_evaluations"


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


# A field every document in the collection must have if this backend wrote it.
_REQUIRED_FIELD = {WORKSPACES: "owner_id", DOCUMENTS: "workspace_id", CHUNKS: "document_id"}


async def check_database_is_compatible(db: AsyncDatabase) -> None:
    """Refuse to start on a database holding another backend's data (e.g. the earlier Java backend's).

    Different schemas in the same collections would otherwise fail later with confusing errors (such as a unique
    index build failing on documents that have no `document_id`). Nothing is modified.
    """
    for collection, field in _REQUIRED_FIELD.items():
        if await db[collection].find_one({field: {"$exists": False}}, projection={"_id": 1}) is not None:
            raise RuntimeError(
                f"Database '{db.name}' already has documents in '{collection}' that were not written by this backend "
                f"(they have no '{field}'), for example data from the earlier Java backend. Set MONGODB_DATABASE to an "
                "empty database, such as 'research_intelligence_py'."
            )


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

import uuid

import pytest
from pymongo import AsyncMongoClient

from app.database import check_database_is_compatible, ensure_indexes

pytestmark = pytest.mark.integration


async def test_refuses_a_database_that_holds_another_backends_data(mongo_uri):
    client = AsyncMongoClient(mongo_uri, tz_aware=True)
    try:
        db = client[f"test_{uuid.uuid4().hex[:8]}"]
        await check_database_is_compatible(db)  # an empty database is fine
        await db["document_chunks"].insert_one({"_id": "chunk-1", "documentId": "d1", "content": "from the Java backend"})
        with pytest.raises(RuntimeError, match="MONGODB_DATABASE"):
            await check_database_is_compatible(db)
        assert await db["document_chunks"].count_documents({}) == 1  # nothing was modified or deleted
    finally:
        await client.close()


async def test_accepts_a_database_this_backend_already_uses(mongo_uri):
    client = AsyncMongoClient(mongo_uri, tz_aware=True)
    try:
        db = client[f"test_{uuid.uuid4().hex[:8]}"]
        await ensure_indexes(db)
        await db["document_chunks"].insert_one({"document_id": "d1", "chunk_index": 0, "content": "ok"})
        await check_database_is_compatible(db)
    finally:
        await client.close()

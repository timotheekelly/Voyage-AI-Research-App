from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.database import CHUNKS
from app.models.chunk import DocumentChunk


class ChunkRepository:
    def __init__(self, db: AsyncDatabase):
        self._col = db[CHUNKS]

    async def insert_many(self, chunks: list[DocumentChunk]) -> None:
        if chunks:
            await self._col.insert_many([c.to_mongo() for c in chunks])

    async def delete_for_document(self, document_id: ObjectId) -> int:
        return (await self._col.delete_many({"document_id": document_id})).deleted_count

    async def count_for_document(self, document_id: ObjectId) -> int:
        return await self._col.count_documents({"document_id": document_id})

    async def list_for_document(self, document_id: ObjectId) -> list[dict]:
        return await self._col.find({"document_id": document_id}).sort("chunk_index", 1).to_list()

    async def mark_ready(self, document_id: ObjectId) -> None:
        # `ready` is a filter field, not the embedded field, so this update does not trigger re-embedding.
        await self._col.update_many({"document_id": document_id}, {"$set": {"ready": True}})

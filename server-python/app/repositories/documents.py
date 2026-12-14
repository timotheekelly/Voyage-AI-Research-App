from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.database import DOCUMENTS
from app.models.document import ProcessingStatus, ResearchDocument


class DocumentRepository:
    def __init__(self, db: AsyncDatabase):
        self._col = db[DOCUMENTS]

    async def insert(self, doc: ResearchDocument) -> None:
        await self._col.insert_one(doc.to_mongo())

    async def find(self, document_id: ObjectId) -> ResearchDocument | None:
        raw = await self._col.find_one({"_id": document_id})
        return ResearchDocument.from_mongo(raw) if raw else None

    async def find_many(self, ids: list[ObjectId]) -> list[ResearchDocument]:
        return [ResearchDocument.from_mongo(d) async for d in self._col.find({"_id": {"$in": ids}})]

    async def list_in_workspaces(self, workspace_ids: list[ObjectId]) -> list[ResearchDocument]:
        cursor = self._col.find({"workspace_id": {"$in": workspace_ids}}).sort("uploaded_at", -1)
        return [ResearchDocument.from_mongo(d) async for d in cursor]

    async def list_by_status(self, status: ProcessingStatus) -> list[ResearchDocument]:
        cursor = self._col.find({"processing_status": status.value})
        return [ResearchDocument.from_mongo(d) async for d in cursor]

    async def set_status(self, document_id: ObjectId, status: ProcessingStatus, failure_reason: str | None = None) -> None:
        await self._col.update_one(
            {"_id": document_id},
            {"$set": {"processing_status": status.value, "failure_reason": failure_reason}},
        )

    async def set_chunks_stored(self, document_id: ObjectId, page_count: int, chunk_count: int, stored_at: datetime) -> None:
        await self._col.update_one(
            {"_id": document_id},
            {"$set": {"page_count": page_count, "chunk_count": chunk_count, "chunks_stored_at": stored_at}},
        )

    async def delete(self, document_id: ObjectId) -> None:
        await self._col.delete_one({"_id": document_id})

    async def distinct(self, field: str, workspace_ids: list[ObjectId]) -> list[Any]:
        return await self._col.distinct(field, {"workspace_id": {"$in": workspace_ids}})

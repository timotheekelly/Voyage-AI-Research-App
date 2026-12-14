from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.database import EVALUATIONS


class EvaluationRepository:
    """Evaluations are stored as plain documents (see EvaluationService for the shape)."""

    def __init__(self, db: AsyncDatabase):
        self._col = db[EVALUATIONS]

    async def insert(self, evaluation: dict[str, Any]) -> None:
        await self._col.insert_one(evaluation)

    async def update(self, evaluation_id: ObjectId, fields: dict[str, Any]) -> None:
        await self._col.update_one({"_id": evaluation_id}, {"$set": fields})

    async def find(self, evaluation_id: ObjectId) -> dict[str, Any] | None:
        return await self._col.find_one({"_id": evaluation_id})

    async def list_for_user(self, user_id: str) -> list[dict[str, Any]]:
        return await self._col.find({"created_by": user_id}).sort("created_at", -1).to_list()

    async def delete(self, evaluation_id: ObjectId) -> None:
        await self._col.delete_one({"_id": evaluation_id})

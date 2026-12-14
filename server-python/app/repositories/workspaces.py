from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.collation import Collation

from app.database import WORKSPACES
from app.models.workspace import ResearchWorkspace

_CASE_INSENSITIVE = Collation(locale="en", strength=2)


class WorkspaceRepository:
    def __init__(self, db: AsyncDatabase):
        self._col = db[WORKSPACES]

    async def insert(self, workspace: ResearchWorkspace) -> None:
        await self._col.insert_one(workspace.to_mongo())

    async def upsert(self, workspace: ResearchWorkspace) -> None:
        await self._col.replace_one({"_id": workspace.id}, workspace.to_mongo(), upsert=True)

    async def find(self, workspace_id: ObjectId) -> ResearchWorkspace | None:
        doc = await self._col.find_one({"_id": workspace_id})
        return ResearchWorkspace.from_mongo(doc) if doc else None

    async def list_for_member(self, user_id: str) -> list[ResearchWorkspace]:
        cursor = self._col.find({"member_ids": user_id}).sort("created_at", 1)
        return [ResearchWorkspace.from_mongo(d) async for d in cursor]

    async def owner_has_name(self, owner_id: str, name: str) -> bool:
        found = await self._col.find_one({"owner_id": owner_id, "name": name}, collation=_CASE_INSENSITIVE)
        return found is not None

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from bson import ObjectId


@dataclass(slots=True)
class ResearchWorkspace:
    id: ObjectId
    name: str
    description: str | None
    owner_id: str
    member_ids: list[str]
    created_at: datetime

    def has_member(self, user_id: str) -> bool:
        return user_id in self.member_ids

    def to_mongo(self) -> dict[str, Any]:
        return {
            "_id": self.id,
            "name": self.name,
            "description": self.description,
            "owner_id": self.owner_id,
            "member_ids": self.member_ids,
            "created_at": self.created_at,
        }

    @classmethod
    def from_mongo(cls, d: dict[str, Any]) -> "ResearchWorkspace":
        return cls(d["_id"], d["name"], d.get("description"), d["owner_id"], d["member_ids"], d["created_at"])

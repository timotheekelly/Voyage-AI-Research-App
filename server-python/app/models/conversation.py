from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from bson import ObjectId


class MessageRole(StrEnum):
    USER = "USER"
    ASSISTANT = "ASSISTANT"


@dataclass(slots=True)
class StoredCitation:
    """A verified reference to a retrieved chunk, as stored inside an assistant message."""

    reference: int
    document_id: ObjectId
    chunk_id: ObjectId
    title: str
    page_number: int | None
    section_title: str | None
    passage: str
    score: float | None

    def to_mongo(self) -> dict[str, Any]:
        return {
            "reference": self.reference,
            "document_id": self.document_id,
            "chunk_id": self.chunk_id,
            "title": self.title,
            "page_number": self.page_number,
            "section_title": self.section_title,
            "passage": self.passage,
            "score": self.score,
        }

    @classmethod
    def from_mongo(cls, d: dict[str, Any]) -> "StoredCitation":
        return cls(
            d["reference"],
            d["document_id"],
            d["chunk_id"],
            d["title"],
            d.get("page_number"),
            d.get("section_title"),
            d["passage"],
            d.get("score"),
        )


@dataclass(slots=True)
class Conversation:
    id: ObjectId
    workspace_id: ObjectId | None
    user_id: str
    title: str
    created_at: datetime
    updated_at: datetime

    def to_mongo(self) -> dict[str, Any]:
        return {
            "_id": self.id,
            "workspace_id": self.workspace_id,
            "user_id": self.user_id,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_mongo(cls, d: dict[str, Any]) -> "Conversation":
        return cls(d["_id"], d.get("workspace_id"), d["user_id"], d["title"], d["created_at"], d["updated_at"])


@dataclass(slots=True)
class ChatMessage:
    """Messages live in their own collection so a conversation document never grows without bound."""

    id: ObjectId
    conversation_id: ObjectId
    role: MessageRole
    content: str
    created_at: datetime
    citations: list[StoredCitation] = field(default_factory=list)

    def to_mongo(self) -> dict[str, Any]:
        return {
            "_id": self.id,
            "conversation_id": self.conversation_id,
            "role": self.role.value,
            "content": self.content,
            "citations": [c.to_mongo() for c in self.citations],
            "created_at": self.created_at,
        }

    @classmethod
    def from_mongo(cls, d: dict[str, Any]) -> "ChatMessage":
        return cls(
            d["_id"],
            d["conversation_id"],
            MessageRole(d["role"]),
            d["content"],
            d["created_at"],
            [StoredCitation.from_mongo(c) for c in d.get("citations", [])],
        )

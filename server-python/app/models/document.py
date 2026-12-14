from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from bson import ObjectId


class ProcessingStatus(StrEnum):
    UPLOADING = "UPLOADING"
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"


@dataclass(slots=True)
class DocumentMetadata:
    author: str | None = None
    publication_year: int | None = None
    source: str | None = None
    document_type: str = "document"
    tags: list[str] = field(default_factory=list)

    def to_mongo(self) -> dict[str, Any]:
        return {
            "author": self.author,
            "publication_year": self.publication_year,
            "source": self.source,
            "document_type": self.document_type,
            "tags": self.tags,
        }

    @classmethod
    def from_mongo(cls, d: dict[str, Any]) -> "DocumentMetadata":
        return cls(
            d.get("author"),
            d.get("publication_year"),
            d.get("source"),
            d.get("document_type", "document"),
            d.get("tags", []),
        )


@dataclass(slots=True)
class ResearchDocument:
    """Document metadata. The original file lives outside MongoDB (see FileStorage), referenced by storage_key."""

    id: ObjectId
    workspace_id: ObjectId
    title: str
    filename: str
    content_type: str
    metadata: DocumentMetadata
    processing_status: ProcessingStatus
    storage_key: str
    size_bytes: int
    uploaded_at: datetime
    failure_reason: str | None = None
    page_count: int | None = None
    chunk_count: int | None = None
    # When all chunks were inserted; embedding readiness is awaited from this point.
    chunks_stored_at: datetime | None = None

    def to_mongo(self) -> dict[str, Any]:
        return {
            "_id": self.id,
            "workspace_id": self.workspace_id,
            "title": self.title,
            "filename": self.filename,
            "content_type": self.content_type,
            "metadata": self.metadata.to_mongo(),
            "processing_status": self.processing_status.value,
            "failure_reason": self.failure_reason,
            "storage_key": self.storage_key,
            "size_bytes": self.size_bytes,
            "page_count": self.page_count,
            "chunk_count": self.chunk_count,
            "chunks_stored_at": self.chunks_stored_at,
            "uploaded_at": self.uploaded_at,
        }

    @classmethod
    def from_mongo(cls, d: dict[str, Any]) -> "ResearchDocument":
        return cls(
            id=d["_id"],
            workspace_id=d["workspace_id"],
            title=d["title"],
            filename=d["filename"],
            content_type=d["content_type"],
            metadata=DocumentMetadata.from_mongo(d.get("metadata", {})),
            processing_status=ProcessingStatus(d["processing_status"]),
            storage_key=d["storage_key"],
            size_bytes=d["size_bytes"],
            uploaded_at=d["uploaded_at"],
            failure_reason=d.get("failure_reason"),
            page_count=d.get("page_count"),
            chunk_count=d.get("chunk_count"),
            chunks_stored_at=d.get("chunks_stored_at"),
        )

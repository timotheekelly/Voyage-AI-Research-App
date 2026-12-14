from dataclasses import dataclass
from typing import Any

from bson import ObjectId

from app.models.document import DocumentMetadata


@dataclass(slots=True)
class DocumentChunk:
    """A searchable passage.

    There is deliberately no embedding field: Atlas automated embedding generates the vector from `content`
    inside the vector search index, so the application never computes or stores it.

    `ready` is flipped to true only once the parent document's embeddings are queryable; every retrieval
    filters on it so half-processed documents are never searched.
    """

    id: ObjectId
    document_id: ObjectId
    workspace_id: ObjectId
    chunk_index: int
    content: str
    page_number: int | None
    section_title: str | None
    start_offset: int
    end_offset: int
    token_count: int
    metadata: DocumentMetadata
    ready: bool = False

    def to_mongo(self) -> dict[str, Any]:
        return {
            "_id": self.id,
            "document_id": self.document_id,
            "workspace_id": self.workspace_id,
            "chunk_index": self.chunk_index,
            "content": self.content,
            "page_number": self.page_number,
            "section_title": self.section_title,
            "start_offset": self.start_offset,
            "end_offset": self.end_offset,
            "token_count": self.token_count,
            "metadata": self.metadata.to_mongo(),
            "ready": self.ready,
        }

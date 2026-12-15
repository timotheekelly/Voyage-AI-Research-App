from dataclasses import dataclass

from bson import ObjectId


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    """One passage returned by Vector Search, with its similarity score."""

    chunk_id: ObjectId
    document_id: ObjectId
    content: str
    page_number: int | None
    section_title: str | None
    score: float | None

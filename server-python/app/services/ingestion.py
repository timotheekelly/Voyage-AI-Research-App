"""Document ingestion: extract -> normalize -> chunk -> store, then wait for Atlas to embed.

Embeddings are NOT computed here. Atlas automated embedding watches document_chunks.content and generates vectors
asynchronously inside the vector search index, so there is no application-side embedding pipeline to build, scale,
retry or keep in sync. After the chunks are stored the document stays PROCESSING; ReadinessMonitor marks it READY
only once its chunks are actually queryable.
"""

import asyncio
import logging
from datetime import UTC, datetime

from bson import ObjectId

from app.config import Settings
from app.errors import ApiException
from app.ingestion.chunker import chunk_pages
from app.ingestion.extract import DocumentExtractionError, extract
from app.models.chunk import DocumentChunk
from app.models.document import ProcessingStatus, ResearchDocument
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.services.file_storage import FileStorage

log = logging.getLogger(__name__)


class IngestionQueue:
    """A bounded in-process queue (no Celery/Redis): when it is full, uploads are rejected with 503."""

    def __init__(self, maxsize: int):
        self._queue: asyncio.Queue[ObjectId] = asyncio.Queue(maxsize=maxsize)

    def submit(self, document_id: ObjectId) -> None:
        try:
            self._queue.put_nowait(document_id)
        except asyncio.QueueFull as exc:
            raise ApiException.unavailable(
                "INGESTION_BUSY", "The ingestion queue is full. Please try again shortly.", exc
            ) from exc

    async def get(self) -> ObjectId:
        return await self._queue.get()

    def task_done(self) -> None:
        self._queue.task_done()


class IngestionService:
    def __init__(self, documents: DocumentRepository, chunks: ChunkRepository, storage: FileStorage, settings: Settings):
        self._documents, self._chunks, self._storage, self._s = documents, chunks, storage, settings

    async def ingest(self, document_id: ObjectId) -> None:
        doc = await self._documents.find(document_id)
        if doc is None or doc.processing_status is not ProcessingStatus.PROCESSING:
            return
        try:
            data = await self._storage.load(doc.storage_key)
            # PDF parsing and tokenizing are CPU-bound: run them in a worker thread, not on the event loop.
            page_count, chunks = await asyncio.to_thread(self._build_chunks, doc, data)
            await self._chunks.delete_for_document(doc.id)  # idempotent on retry
            await self._chunks.insert_many(chunks)
            # Stays PROCESSING: chunks exist, but their embeddings are not known to be queryable yet.
            await self._documents.set_chunks_stored(doc.id, page_count, len(chunks), datetime.now(UTC))
            log.info("Stored %d chunks for document %s; awaiting Atlas embeddings", len(chunks), doc.id)
        except DocumentExtractionError as exc:
            await self.fail(doc, str(exc))
        except Exception:
            log.exception("Ingestion failed for document %s", doc.id)
            await self.fail(doc, "Ingestion failed unexpectedly.")

    def _build_chunks(self, doc: ResearchDocument, data: bytes) -> tuple[int, list[DocumentChunk]]:
        pages = extract(doc.content_type, data)
        pieces = chunk_pages(pages, self._s.chunk_size, self._s.chunk_overlap)
        if not pieces:
            raise DocumentExtractionError("The document produced no searchable text.")
        # Page and section information is kept on every chunk so citations can point back to the exact source.
        chunks = [
            DocumentChunk(
                ObjectId(),
                doc.id,
                doc.workspace_id,
                p.index,
                p.text,
                p.page_number,
                p.section_title,
                p.start_offset,
                p.end_offset,
                p.token_count,
                doc.metadata,
            )
            for p in pieces
        ]
        return len({p.page_number for p in pages}), chunks

    async def fail(self, doc: ResearchDocument, reason: str) -> None:
        """Mark FAILED and remove partial output, so a FAILED document never has searchable chunks."""
        try:
            await self._chunks.delete_for_document(doc.id)
        except Exception:
            log.warning("Could not clean up chunks for failed document %s", doc.id, exc_info=True)
        await self._documents.set_status(doc.id, ProcessingStatus.FAILED, reason)
        log.warning("Document %s marked FAILED: %s", doc.id, reason)


async def ingestion_worker(queue: IngestionQueue, service: IngestionService) -> None:
    while True:
        document_id = await queue.get()
        try:
            await service.ingest(document_id)
        except Exception:
            log.exception("Unexpected ingestion worker error for %s", document_id)
        finally:
            queue.task_done()

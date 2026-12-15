"""Decides when a PROCESSING document becomes READY.

Atlas exposes no per-document "embedded" status API (the docs describe none, and warn against modifying the
internal collection that holds the vectors). Readiness is therefore defined by what matters to the user: an exact
vector search filtered to this document must return ALL of its chunks, which can only happen once Atlas has embedded
and indexed every one. This uses only the documented $vectorSearch stage. Each probe embeds one short string at query
time (it counts against the embedding rate limit), so keep the poll interval modest on rate-limited clusters.

A document that is not queryable within READINESS_TIMEOUT_SECONDS becomes FAILED with a reason, so it never appears
READY early and never stays PROCESSING forever. State lives in MongoDB, so this also recovers after a restart.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from app.config import Settings
from app.errors import ApiException
from app.models.document import ProcessingStatus, ResearchDocument
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.retrieval.vector_search import VectorSearch

log = logging.getLogger(__name__)


class ReadinessMonitor:
    def __init__(self, documents: DocumentRepository, chunks: ChunkRepository, search: VectorSearch, settings: Settings):
        self._documents, self._chunks, self._search, self._s = documents, chunks, search, settings

    async def run_forever(self) -> None:
        while True:
            await asyncio.sleep(self._s.readiness_poll_interval_seconds)
            try:
                await self.check_processing_documents()
            except Exception:
                log.exception("Readiness sweep failed")

    async def check_processing_documents(self) -> None:
        for doc in await self._documents.list_by_status(ProcessingStatus.PROCESSING):
            try:
                await self.check(doc)
            except Exception as exc:
                log.warning("Readiness check for document %s failed: %s", doc.id, exc)

    async def check(self, doc: ResearchDocument) -> None:
        now = datetime.now(UTC)
        timeout = timedelta(seconds=self._s.readiness_timeout_seconds)
        if doc.chunks_stored_at is None:
            # Still extracting, or the app stopped mid-ingestion.
            if doc.uploaded_at + timeout < now:
                await self._fail(doc, "Ingestion did not complete.")
            return
        last_problem: str | None = None
        try:
            probe = doc.title or "document"
            if await self._search.all_chunks_queryable(doc.id, doc.chunk_count or 0, probe):
                await self._chunks.mark_ready(doc.id)
                await self._documents.set_status(doc.id, ProcessingStatus.READY)
                log.info("Document %s is READY (%s chunks queryable)", doc.id, doc.chunk_count)
                return
        except ApiException as exc:
            last_problem = exc.message
        if doc.chunks_stored_at + timeout < now:
            minutes = int(timeout.total_seconds() // 60)
            await self._fail(
                doc,
                f"Embeddings were not queryable within {minutes} minutes."
                + (f" Last check: {last_problem}" if last_problem else ""),
            )

    async def _fail(self, doc: ResearchDocument, reason: str) -> None:
        await self._chunks.delete_for_document(doc.id)
        await self._documents.set_status(doc.id, ProcessingStatus.FAILED, reason)
        log.warning("Document %s marked FAILED: %s", doc.id, reason)

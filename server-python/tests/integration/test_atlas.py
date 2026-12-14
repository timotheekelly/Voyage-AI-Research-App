"""End-to-end against a real Atlas deployment. SKIPPED unless ATLAS_TEST_URI is set.

Prerequisites (see README): a cluster with automated embedding, the two indexes from atlas/ created on the test
database's document_chunks collection, and Native Reranking enabled (for the rerank step). The LLM is not involved;
retrieval services are called directly. Run:
    ATLAS_TEST_URI=... ATLAS_TEST_DATABASE=research_it uv run pytest -m atlas
"""

import os
import uuid
from datetime import UTC, datetime

import pytest
from bson import ObjectId

from app.config import Settings
from app.database import create_client, ensure_indexes
from app.models.document import DocumentMetadata, ProcessingStatus
from app.models.workspace import ResearchWorkspace
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.repositories.workspaces import WorkspaceRepository
from app.retrieval.atlas import AtlasChunkSearch
from app.retrieval.indexes import AtlasIndexService
from app.retrieval.resolver import RetrievalRequestResolver
from app.retrieval.services import (
    FilteredRetrievalService,
    HybridRetrievalService,
    RerankingRetrievalService,
    VectorRetrievalService,
)
from app.schemas.retrieval import Filters, Reranking, RetrievalStrategy, YearRange
from app.services.documents import DocumentService
from app.services.file_storage import FileStorage
from app.services.ingestion import IngestionQueue, IngestionService
from app.services.readiness import ReadinessMonitor
from app.services.workspaces import WorkspaceService
from tests.conftest import wait_until

pytestmark = [pytest.mark.atlas, pytest.mark.skipif(not os.getenv("ATLAS_TEST_URI"), reason="ATLAS_TEST_URI not set")]

TEXT = (
    "The AP1000 is a pressurized water reactor design with passive safety systems. "
    "Passive cooling removes decay heat without pumps, relying on gravity and natural circulation. "
    "Separately, solar photovoltaic costs have fallen sharply over the last decade."
)


async def test_ingested_document_becomes_ready_and_is_retrievable_by_every_strategy(tmp_path):
    settings = Settings(
        mongodb_uri=os.environ["ATLAS_TEST_URI"],
        auth_mode="dev",
        file_storage_dir=tmp_path,
        mongodb_database=os.getenv("ATLAS_TEST_DATABASE", "research_it"),
    )
    client = create_client(settings)
    try:
        db = client[settings.mongodb_database]
        await ensure_indexes(db)
        indexes = AtlasIndexService(db, 1)
        assert await indexes.unavailable_reason(settings.atlas_vector_search_index) is None
        assert await indexes.unavailable_reason(settings.atlas_search_index) is None

        user = f"atlas-it-{uuid.uuid4().hex[:6]}"
        workspace = ResearchWorkspace(ObjectId(), "IT", None, user, [user], datetime.now(UTC))
        await WorkspaceRepository(db).insert(workspace)
        documents, chunks = DocumentRepository(db), ChunkRepository(db)
        storage = FileStorage(tmp_path)
        queue = IngestionQueue(5)
        service = DocumentService(documents, chunks, WorkspaceService(WorkspaceRepository(db)), storage, queue, settings)

        class Upload:  # minimal UploadFile stand-in
            filename = "ap1000.txt"

            async def read(self, _n):
                return TEXT.encode()

        doc = await service.upload(
            user,
            str(workspace.id),
            Upload(),
            DocumentMetadata(author="IT", publication_year=2024, document_type="report", tags=["nuclear"]),
            "AP1000 notes",
        )
        await IngestionService(documents, chunks, storage, settings).ingest(await queue.get())

        search = AtlasChunkSearch(db, settings, indexes)
        monitor = ReadinessMonitor(documents, chunks, search, settings)

        async def ready():
            await monitor.check_processing_documents()
            return (await documents.find(doc.id)).processing_status is ProcessingStatus.READY

        await wait_until(ready, max_wait=600, interval=10)  # READY only after Atlas embedded every chunk

        resolver = RetrievalRequestResolver(settings)
        scope = [workspace.id]
        assert (await VectorRetrievalService(search, settings).retrieve("passive safety in reactors", scope)).passages
        hybrid = HybridRetrievalService(search, resolver, settings)
        assert (await hybrid.retrieve("AP1000", scope, RetrievalStrategy.TEXT)).passages  # lexical, exact term
        assert (await hybrid.retrieve("AP1000", scope, RetrievalStrategy.HYBRID)).passages  # $rankFusion
        filtered = FilteredRetrievalService(search, resolver, settings)
        match = Filters(publicationYear=YearRange(min=2020, max=2026), documentTypes=["report"], tags=["nuclear"])
        assert (await filtered.retrieve("reactor", scope, RetrievalStrategy.HYBRID, None, match)).passages
        no_match = Filters(publicationYear=YearRange(min=1990, max=1999))
        assert not (await filtered.retrieve("reactor", scope, RetrievalStrategy.HYBRID, None, no_match)).passages
        # another tenant's workspace returns nothing for the same query
        assert not (await VectorRetrievalService(search, settings).retrieve("AP1000 reactor", [ObjectId()])).passages
        # $rerank needs Native Reranking enabled in Project Settings; otherwise this raises a clear 503.
        reranked = await RerankingRetrievalService(search, resolver, settings).retrieve(
            "passive cooling",
            scope,
            RetrievalStrategy.HYBRID,
            Reranking(enabled=True, candidateCount=10, finalResultCount=2),
        )
        assert reranked.reranking_enabled and len(reranked.passages) <= 2
    finally:
        await client.close()

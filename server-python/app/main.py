"""Application factory and lifespan: one MongoDB client and one set of background workers, shared by every request."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, conversations, documents, not_implemented, workspaces
from app.config import Settings, get_settings
from app.database import create_client, ensure_indexes
from app.errors import register_exception_handlers
from app.generation.llm import AnswerGenerator
from app.logging_config import configure_logging
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.retrieval.indexes import AtlasIndexService
from app.retrieval.vector_search import VectorSearch
from app.services.file_storage import FileStorage
from app.services.ingestion import IngestionQueue, IngestionService, ingestion_worker
from app.services.readiness import ReadinessMonitor


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        client = create_client(settings)
        db = client[settings.mongodb_database]
        await ensure_indexes(db)

        vector_search = VectorSearch(db, settings, AtlasIndexService(db))
        generator = AnswerGenerator(settings)
        ingestion_queue = IngestionQueue(settings.ingestion_queue_size)
        app.state.settings = settings
        app.state.db = db
        app.state.vector_search = vector_search
        app.state.generator = generator
        app.state.storage = FileStorage(settings.file_storage_dir)
        app.state.ingestion_queue = ingestion_queue

        documents_repo, chunks_repo = DocumentRepository(db), ChunkRepository(db)
        ingestion = IngestionService(documents_repo, chunks_repo, app.state.storage, settings)
        # Bounded in-process workers instead of a distributed task queue.
        tasks = [
            asyncio.create_task(ingestion_worker(ingestion_queue, ingestion)) for _ in range(settings.ingestion_workers)
        ]
        tasks.append(
            asyncio.create_task(ReadinessMonitor(documents_repo, chunks_repo, vector_search, settings).run_forever())
        )
        try:
            yield
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await generator.aclose()
            await client.close()

    app = FastAPI(
        title="Research Intelligence API",
        version="0.1.0",
        lifespan=lifespan,
        description="Research assistant on MongoDB Atlas and Voyage AI. Part 1: document ingestion, automated "
        "embeddings, vector search and cited answers. API versions 2-5 are not implemented yet.",
    )
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
        max_age=3600,
    )
    register_exception_handlers(app)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "UP"}

    for router in (workspaces.router, documents.router, conversations.router, chat.router):
        app.include_router(router, prefix="/api/v1")
    for version in ("v2", "v3", "v4", "v5"):
        app.include_router(not_implemented.router, prefix=f"/api/{version}")
    return app


def get_app() -> FastAPI:
    """Entry point for `uvicorn app.main:get_app --factory`."""
    return create_app()

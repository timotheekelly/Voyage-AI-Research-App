"""Application factory and lifespan: one MongoDB client, one set of background workers, shared by every request."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from bson import ObjectId
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, conversations, documents, evaluations, retrieval_options, workspaces
from app.config import Settings, get_settings
from app.database import check_database_is_compatible, create_client, ensure_indexes
from app.errors import register_exception_handlers
from app.generation.llm import AnswerGenerator
from app.logging_config import configure_logging
from app.models.workspace import ResearchWorkspace
from app.repositories.chunks import ChunkRepository
from app.repositories.documents import DocumentRepository
from app.repositories.evaluations import EvaluationRepository
from app.repositories.workspaces import WorkspaceRepository
from app.retrieval.atlas import AtlasChunkSearch
from app.retrieval.indexes import AtlasIndexService
from app.retrieval.resolver import RetrievalRequestResolver
from app.retrieval.services import OptimizedRetrievalService
from app.security import JwtVerifier
from app.services.evaluation import EvaluationQueue, EvaluationRunner, evaluation_worker
from app.services.file_storage import FileStorage
from app.services.ingestion import IngestionQueue, IngestionService, ingestion_worker
from app.services.readiness import ReadinessMonitor
from app.services.workspaces import WorkspaceService

log = logging.getLogger(__name__)

VERSIONS = ("v1", "v2", "v3", "v4", "v5")
# Fixed ids so test.http and docs can refer to the dev workspaces.
DEV_WORKSPACE_ID = ObjectId("6a0000000000000000000001")
OTHER_WORKSPACE_ID = ObjectId("6a0000000000000000000002")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        client = create_client(settings)
        db = client[settings.mongodb_database]
        await check_database_is_compatible(db)
        await ensure_indexes(db)

        indexes = AtlasIndexService(db, settings.index_check_ttl_seconds)
        chunk_search = AtlasChunkSearch(db, settings, indexes)
        generator = AnswerGenerator(settings)
        ingestion_queue = IngestionQueue(settings.ingestion_queue_size)
        evaluation_queue = EvaluationQueue(10)
        app.state.settings = settings
        app.state.db = db
        app.state.indexes = indexes
        app.state.chunk_search = chunk_search
        app.state.generator = generator
        app.state.storage = FileStorage(settings.file_storage_dir)
        app.state.ingestion_queue = ingestion_queue
        app.state.evaluation_queue = evaluation_queue
        if settings.auth_mode == "jwt":
            app.state.jwt_verifier = JwtVerifier(settings)  # fails fast if no issuer is configured
        elif settings.seed_dev_data:
            await seed_dev_data(db, settings)

        documents_repo, chunks_repo = DocumentRepository(db), ChunkRepository(db)
        ingestion = IngestionService(documents_repo, chunks_repo, app.state.storage, settings)
        workspace_service = WorkspaceService(WorkspaceRepository(db))
        resolver = RetrievalRequestResolver(settings)
        runner = EvaluationRunner(
            EvaluationRepository(db),
            workspace_service,
            lambda: OptimizedRetrievalService(app.state.chunk_search, indexes, resolver, settings),
        )
        # Bounded in-process workers instead of a distributed task queue.
        tasks = [
            asyncio.create_task(ingestion_worker(ingestion_queue, ingestion)) for _ in range(settings.ingestion_workers)
        ]
        tasks.append(asyncio.create_task(evaluation_worker(evaluation_queue, runner)))
        tasks.append(
            asyncio.create_task(ReadinessMonitor(documents_repo, chunks_repo, chunk_search, settings).run_forever())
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
        description="Research assistant on MongoDB Atlas and Voyage AI. Five API versions run side by side.",
    )
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
        max_age=3600,
    )
    register_exception_handlers(app)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "UP"}

    for version in VERSIONS:  # identical contracts in every version
        for router in (workspaces.router, documents.router, conversations.router):
            app.include_router(router, prefix=f"/api/{version}")
    app.include_router(chat.v1, prefix="/api/v1")
    app.include_router(chat.v2, prefix="/api/v2")
    app.include_router(chat.v3, prefix="/api/v3")
    for version, router in (("v4", chat.v4), ("v5", chat.v5)):
        app.include_router(router, prefix=f"/api/{version}")
        app.include_router(retrieval_options.router, prefix=f"/api/{version}")
    app.include_router(evaluations.router, prefix="/api/v5")
    return app


async def seed_dev_data(db, settings: Settings) -> None:
    """Dev only: one workspace the dev user owns, and one they cannot access (tenant isolation demo)."""
    repo = WorkspaceRepository(db)
    now = datetime.now(UTC)
    await repo.upsert(
        ResearchWorkspace(
            DEV_WORKSPACE_ID,
            "Nuclear Energy Research",
            "Academic research into nuclear power",
            settings.dev_user_id,
            [settings.dev_user_id],
            now,
        )
    )
    await repo.upsert(
        ResearchWorkspace(
            OTHER_WORKSPACE_ID,
            "Other Team (no access)",
            "Owned by another user; the dev user cannot see it",
            "user-002",
            ["user-002"],
            now,
        )
    )
    log.warning(
        "Dev seed data enabled; every request is authenticated as '%s'. Never use this in production.", settings.dev_user_id
    )


def get_app() -> FastAPI:
    """Entry point for `uvicorn app.main:get_app --factory`."""
    return create_app()

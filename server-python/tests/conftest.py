"""Shared fixtures.

Integration tests run the real FastAPI app against a REAL MongoDB (Testcontainers `mongo:8.0`). Only the two things a
plain MongoDB cannot or should not do are replaced: the Atlas-only search execution (AtlasChunkSearch: Atlas Search,
automated embedding, $rankFusion, $rerank) and the paid LLM call. Those are covered by the pipeline-shape unit tests
and the opt-in Atlas suite (tests/integration/test_atlas.py).
"""

import asyncio
import shutil
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from bson import ObjectId
from fastapi import FastAPI, Request

from app.config import Settings
from app.main import create_app
from app.models.document import DocumentMetadata, ProcessingStatus, ResearchDocument
from app.repositories.documents import DocumentRepository
from app.retrieval.types import RetrievalOutcome, RetrievalQuery, RetrievedChunk
from app.security import authenticate


@pytest.fixture(scope="session")
def mongo_uri() -> str:
    try:
        from testcontainers.mongodb import MongoDbContainer

        container = MongoDbContainer("mongo:8.0")
        container.start()
    except Exception as exc:  # Docker not available
        pytest.skip(f"Docker is required for integration tests: {exc}")
    yield container.get_connection_url()
    container.stop()


class FakeChunkSearch:
    """Stands in for AtlasChunkSearch. Records every query; returns configurable passages or raises."""

    def __init__(self) -> None:
        self.queries: list[RetrievalQuery] = []
        self.passages: list[RetrievedChunk] = []
        self.error: Exception | None = None
        self.queryable = False

    def reset(self) -> None:
        self.queries.clear()
        self.passages = []
        self.error = None
        self.queryable = False

    async def search(self, q: RetrievalQuery) -> RetrievalOutcome:
        self.queries.append(q)
        if self.error:
            raise self.error
        return RetrievalOutcome(self.passages[: q.final_count], len(self.passages), q.strategy, q.rerank, 12)

    async def all_chunks_queryable(self, *_args, **_kwargs) -> bool:
        return self.queryable


class FakeGenerator:
    def __init__(self) -> None:
        self.answer = "Answer [1]"
        self.error: Exception | None = None
        self.calls = 0

    def reset(self) -> None:
        self.answer, self.error, self.calls = "Answer [1]", None, 0

    async def generate(self, question, passages, titles) -> str:
        self.calls += 1
        if self.error:
            raise self.error
        return self.answer

    async def aclose(self) -> None:
        pass


def make_settings(mongo_uri: str, tmp: Path, **overrides) -> Settings:
    values = {
        "mongodb_uri": mongo_uri,
        "mongodb_database": f"test_{uuid.uuid4().hex[:8]}",
        "auth_mode": "dev",
        "file_storage_dir": tmp,
        "readiness_poll_interval_seconds": 3600,  # the monitor is driven explicitly in tests
        "cors_allowed_origins": "http://localhost:5173",
    }
    return Settings(**{**values, **overrides})


def _test_user(request: Request) -> str:
    # Test-only stand-in for authentication: lets one test act as several users.
    return request.headers.get("X-Test-User", "user-001")


@pytest_asyncio.fixture(scope="session")
async def app(mongo_uri, tmp_path_factory) -> AsyncIterator[FastAPI]:
    storage = tmp_path_factory.mktemp("uploads")
    application = create_app(make_settings(mongo_uri, storage))
    application.dependency_overrides[authenticate] = _test_user
    async with application.router.lifespan_context(application):
        application.state.chunk_search = FakeChunkSearch()
        application.state.generator = FakeGenerator()
        yield application
        await application.state.db.client.drop_database(application.state.db.name)
    shutil.rmtree(storage, ignore_errors=True)


@pytest.fixture
def search(app: FastAPI) -> FakeChunkSearch:
    app.state.chunk_search.reset()
    return app.state.chunk_search


@pytest.fixture
def llm(app: FastAPI) -> FakeGenerator:
    app.state.generator.reset()
    return app.state.generator


class Api:
    """An httpx client acting as one user."""

    def __init__(self, app: FastAPI, user: str):
        self.user = user
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        self._client = httpx.AsyncClient(transport=transport, base_url="http://test", headers={"X-Test-User": user})

    async def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        return await self._client.request(method, url, **kwargs)

    async def get(self, url, **kw):
        return await self.request("GET", url, **kw)  # noqa: E704

    async def post(self, url, **kw):
        return await self.request("POST", url, **kw)  # noqa: E704

    async def delete(self, url, **kw):
        return await self.request("DELETE", url, **kw)  # noqa: E704

    async def create_workspace(self, name: str = "Workspace") -> str:
        response = await self.post("/api/v1/workspaces", json={"name": name, "description": "d"})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    async def aclose(self) -> None:
        await self._client.aclose()


@pytest_asyncio.fixture
async def make_api(app: FastAPI) -> AsyncIterator[Callable[[str | None], Api]]:
    clients: list[Api] = []

    def factory(user: str | None = None) -> Api:
        api = Api(app, user or f"user-{uuid.uuid4().hex[:8]}")  # a fresh user per call keeps tests independent
        clients.append(api)
        return api

    yield factory
    for api in clients:
        await api.aclose()


@pytest_asyncio.fixture
async def api(make_api) -> Api:
    return make_api()


@dataclass
class Fixtures:
    app: FastAPI
    created: list = field(default_factory=list)

    async def save_document(
        self, workspace_id: str, title: str = "Doc", status: ProcessingStatus = ProcessingStatus.READY, **metadata
    ) -> ResearchDocument:
        doc_id = ObjectId()
        doc = ResearchDocument(
            id=doc_id,
            workspace_id=ObjectId(workspace_id),
            title=title,
            filename="f.txt",
            content_type="text/plain",
            metadata=DocumentMetadata(
                **{
                    "author": "Author",
                    "publication_year": 2024,
                    "document_type": "academic-paper",
                    "tags": ["energy"],
                    **metadata,
                }
            ),
            processing_status=status,
            storage_key=f"{doc_id}.txt",
            size_bytes=10,
            uploaded_at=__import__("datetime").datetime.now(__import__("datetime").UTC),
            page_count=1,
            chunk_count=1,
        )
        await DocumentRepository(self.app.state.db).insert(doc)
        return doc

    def passages_for(self, doc: ResearchDocument, n: int = 2) -> list[RetrievedChunk]:
        return [
            RetrievedChunk(ObjectId(), doc.id, doc.workspace_id, f"Passage text {i}.", 3 + i * 4, None, 0.9 - i * 0.1)
            for i in range(n)
        ]


@pytest.fixture
def fixtures(app: FastAPI) -> Fixtures:
    return Fixtures(app)


async def wait_until(predicate, max_wait: float = 15.0, interval: float = 0.1):
    """Poll an async predicate until it returns a truthy value."""
    deadline = asyncio.get_running_loop().time() + max_wait
    while True:
        value = await predicate()
        if value:
            return value
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("Timed out waiting for condition")
        await asyncio.sleep(interval)

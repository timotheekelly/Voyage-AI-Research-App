"""Shared fixtures.

Integration tests run the real FastAPI app against a REAL MongoDB (Testcontainers `mongo:8.0`). Only the two things a
plain MongoDB cannot or should not do are replaced: the Atlas-only vector search (VectorSearch: automated embedding)
and the paid LLM call. The pipeline itself is checked by a unit test.
"""

import asyncio
import shutil
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from bson import ObjectId
from fastapi import FastAPI

from app.config import Settings
from app.main import create_app
from app.models.document import DocumentMetadata, ProcessingStatus, ResearchDocument
from app.models.workspace import DEFAULT_WORKSPACE_ID
from app.repositories.documents import DocumentRepository
from app.retrieval.types import RetrievedChunk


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


class FakeVectorSearch:
    """Stands in for VectorSearch. Records every question; returns configurable passages or raises."""

    def __init__(self) -> None:
        self.questions: list[str] = []
        self.passages: list[RetrievedChunk] = []
        self.error: Exception | None = None
        self.queryable = False

    def reset(self) -> None:
        self.questions.clear()
        self.passages = []
        self.error = None
        self.queryable = False

    async def search(self, question: str) -> list[RetrievedChunk]:
        self.questions.append(question)
        if self.error:
            raise self.error
        return self.passages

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
        "file_storage_dir": tmp,
        "readiness_poll_interval_seconds": 3600,  # the monitor is driven explicitly in tests
    }
    return Settings(**{**values, **overrides})


@pytest_asyncio.fixture(scope="session")
async def app(mongo_uri, tmp_path_factory) -> AsyncIterator[FastAPI]:
    storage = tmp_path_factory.mktemp("uploads")
    application = create_app(make_settings(mongo_uri, storage))
    async with application.router.lifespan_context(application):
        application.state.vector_search = FakeVectorSearch()
        application.state.generator = FakeGenerator()
        yield application
        await application.state.db.client.drop_database(application.state.db.name)
    shutil.rmtree(storage, ignore_errors=True)


@pytest.fixture
def search(app: FastAPI) -> FakeVectorSearch:
    app.state.vector_search.reset()
    return app.state.vector_search


@pytest.fixture
def llm(app: FastAPI) -> FakeGenerator:
    app.state.generator.reset()
    return app.state.generator


class Api:
    """An httpx client talking to the app in-process."""

    def __init__(self, app: FastAPI):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        self._client = httpx.AsyncClient(transport=transport, base_url="http://test")

    async def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        return await self._client.request(method, url, **kwargs)

    async def get(self, url, **kw):
        return await self.request("GET", url, **kw)  # noqa: E704

    async def post(self, url, **kw):
        return await self.request("POST", url, **kw)  # noqa: E704

    async def delete(self, url, **kw):
        return await self.request("DELETE", url, **kw)  # noqa: E704

    async def aclose(self) -> None:
        await self._client.aclose()


@pytest_asyncio.fixture
async def api(app: FastAPI) -> AsyncIterator[Api]:
    client = Api(app)
    yield client
    await client.aclose()


@dataclass
class Fixtures:
    app: FastAPI

    async def save_document(self, title: str = "Doc", status: ProcessingStatus = ProcessingStatus.READY) -> ResearchDocument:
        doc_id = ObjectId()
        doc = ResearchDocument(
            id=doc_id,
            workspace_id=DEFAULT_WORKSPACE_ID,
            title=title,
            filename="f.txt",
            content_type="text/plain",
            metadata=DocumentMetadata(author="Author", publication_year=2024, tags=["energy"]),
            processing_status=status,
            storage_key=f"{doc_id}.txt",
            size_bytes=10,
            uploaded_at=datetime.now(UTC),
            page_count=1,
            chunk_count=1,
        )
        await DocumentRepository(self.app.state.db).insert(doc)
        return doc

    def passages_for(self, doc: ResearchDocument, n: int = 2) -> list[RetrievedChunk]:
        return [RetrievedChunk(ObjectId(), doc.id, f"Passage text {i}.", 3 + i * 4, None, 0.9 - i * 0.1) for i in range(n)]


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

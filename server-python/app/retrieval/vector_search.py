"""Semantic retrieval with Atlas Vector Search and automated embedding.

The vector index (atlas/chunk_vector_index.json) has a field of type `autoEmbed` on `content`. That means:

* Documents: Atlas embeds each chunk with the index's Voyage model after the chunk is inserted. The application
  never calls the Voyage embedding API and stores no vector, so there is no embedding pipeline to build or keep in sync.
* Queries: `$vectorSearch.query` takes the question as plain text; Atlas embeds it with the same model, so the
  query and the documents always share a vector space.
"""

import logging
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import OperationFailure

from app.config import Settings
from app.database import CHUNKS
from app.errors import ApiException
from app.retrieval.indexes import AtlasIndexService
from app.retrieval.types import RetrievedChunk

log = logging.getLogger(__name__)

Pipeline = list[dict[str, Any]]


class VectorSearch:
    def __init__(self, db: AsyncDatabase, settings: Settings, indexes: AtlasIndexService):
        self._col = db[CHUNKS]
        self._settings = settings
        self._indexes = indexes

    async def search(self, question: str) -> list[RetrievedChunk]:
        await self._indexes.require_queryable(self._settings.atlas_vector_search_index)
        return [_to_chunk(d) for d in await self._run(self.build_pipeline(question))]

    def build_pipeline(self, question: str) -> Pipeline:
        s = self._settings
        return [
            {
                "$vectorSearch": {
                    "index": s.atlas_vector_search_index,
                    "path": "content",
                    "query": self._query_value(question),
                    # Approximate (ANN) search: consider numCandidates nearest neighbours, return the best `limit`.
                    "numCandidates": max(s.vector_num_candidates, s.retrieval_limit),
                    "limit": s.retrieval_limit,
                    # Only chunks whose embeddings are confirmed queryable (see ReadinessMonitor). `ready` is
                    # declared as a filter field in the index, which is what lets it pre-filter inside the search.
                    "filter": {"ready": True},
                }
            },
            {"$addFields": {"score": {"$meta": "vectorSearchScore"}}},
            {"$project": {"document_id": 1, "content": 1, "page_number": 1, "section_title": 1, "score": 1}},
        ]

    async def all_chunks_queryable(self, document_id: ObjectId, expected_chunks: int, probe_text: str) -> bool:
        """True once every chunk of a document can be returned through the vector index (see ReadinessMonitor).

        Atlas has no per-document "embedded" status, so this asks the index itself: an exact (ENN) search restricted
        to this document returns exactly the chunks that already have embeddings.
        """
        await self._indexes.require_queryable(self._settings.atlas_vector_search_index)
        limit = min(expected_chunks, 10_000)
        stage = {
            "$vectorSearch": {
                "index": self._settings.atlas_vector_search_index,
                "path": "content",
                "query": self._query_value(probe_text),
                "exact": True,
                "limit": limit,
                "filter": {"document_id": document_id},
            }
        }
        return len(await self._run([stage, {"$project": {"_id": 1}}])) >= limit

    def _query_value(self, text: str) -> Any:
        # The overview docs use a plain string; the $vectorSearch reference defines {"text": "..."}. See settings.
        return {"text": text} if self._settings.atlas_vector_query_as_object else text

    async def _run(self, pipeline: Pipeline) -> list[dict]:
        try:
            cursor = await self._col.aggregate(pipeline)
            return await cursor.to_list()
        except OperationFailure as exc:
            raise _translate(exc) from exc


def _translate(exc: OperationFailure) -> ApiException:
    message = str((exc.details or {}).get("errmsg", exc))
    log.error("Atlas aggregation failed (code %s): %s", exc.code, message)
    if exc.code == 489 or "embedding" in message.lower():
        return ApiException.unavailable(
            "EMBEDDING_UNAVAILABLE",
            "Atlas could not generate the query embedding (the embedding service may be rate-limited). Try again shortly.",
            exc,
        )
    return ApiException.unavailable(
        "SEARCH_REJECTED", "Atlas rejected the search. Check the index definition in atlas/chunk_vector_index.json.", exc
    )


def _to_chunk(d: dict[str, Any]) -> RetrievedChunk:
    score = d.get("score")
    return RetrievedChunk(
        d["_id"],
        d["document_id"],
        d["content"],
        d.get("page_number"),
        d.get("section_title"),
        float(score) if score is not None else None,
    )

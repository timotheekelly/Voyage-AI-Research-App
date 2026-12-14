"""Atlas aggregation pipelines over document_chunks.

This is the only module that knows Atlas stage syntax; the five versioned retrieval services decide WHAT to ask for,
this module decides HOW. Pipelines are built as plain dicts with the PyMongo Async API because that is the visible,
teachable surface of the MongoDB features in use:

* VECTOR  - $vectorSearch with `query` = the question TEXT. The index uses automated embedding (type autoEmbed),
            so Atlas embeds the query with the index's Voyage model. Documents are embedded by Atlas when their
            chunks are inserted; this application never calls the Voyage embedding API itself.
* TEXT    - $search (BM25 lexical match on the literal terms).
* HYBRID  - native $rankFusion over a vector pipeline and a text pipeline (reciprocal rank fusion).
* rerank  - $rerank AFTER the first stage (Atlas does not allow it inside $rankFusion input pipelines).

Access control and metadata filters are part of each stage's own filter, so unauthorized chunks are never retrieved.
"""

import logging
import time
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import OperationFailure

from app.config import Settings
from app.database import CHUNKS
from app.errors import ApiException
from app.retrieval.indexes import AtlasIndexService
from app.retrieval.types import RetrievalOutcome, RetrievalQuery, RetrievedChunk
from app.schemas.retrieval import RetrievalStrategy

log = logging.getLogger(__name__)

Pipeline = list[dict[str, Any]]


class AtlasChunkSearch:
    def __init__(self, db: AsyncDatabase, settings: Settings, indexes: AtlasIndexService):
        self._col = db[CHUNKS]
        self._settings = settings
        self._indexes = indexes

    async def search(self, q: RetrievalQuery) -> RetrievalOutcome:
        if q.strategy is not RetrievalStrategy.TEXT:
            await self._indexes.require_queryable(q.vector_index)
        if q.strategy is not RetrievalStrategy.VECTOR:
            await self._indexes.require_queryable(self._settings.atlas_search_index)

        started = time.perf_counter()
        docs = await self._run(self.build_pipeline(q))
        retrieval_ms = round((time.perf_counter() - started) * 1000)

        candidates = [_to_chunk(d) for d in docs]
        return RetrievalOutcome(candidates[: q.final_count], len(candidates), q.strategy, q.rerank, retrieval_ms)

    def build_pipeline(self, q: RetrievalQuery) -> Pipeline:
        s = self._settings
        candidates = q.candidate_count
        pipeline: Pipeline = []

        if q.strategy is RetrievalStrategy.VECTOR:
            pipeline.append(self._vector_stage(q))
        elif q.strategy is RetrievalStrategy.TEXT:
            pipeline += [self._text_stage(q), {"$limit": candidates}]
        else:
            pipeline += [
                {
                    "$rankFusion": {
                        "input": {
                            "pipelines": {
                                "vector": [self._vector_stage(q)],
                                "text": [self._text_stage(q), {"$limit": candidates}],
                            }
                        },
                        "combination": {"weights": {"vector": s.vector_weight, "text": s.text_weight}},
                    }
                },
                {"$limit": candidates},
            ]

        if q.rerank:
            # $rerank overwrites the "score" metadata with the reranker's relevance score and orders by it.
            pipeline += [
                {
                    "$rerank": {
                        "query": {"text": q.question},
                        "path": "content",
                        "numDocsToRerank": candidates,
                        "model": s.rerank_model,
                    }
                },
                {"$addFields": {"score": {"$meta": "score"}}},
            ]
        else:
            meta = {
                RetrievalStrategy.VECTOR: "vectorSearchScore",
                RetrievalStrategy.TEXT: "searchScore",
                RetrievalStrategy.HYBRID: "score",  # the reciprocal-rank-fusion score
            }[q.strategy]
            pipeline.append({"$addFields": {"score": {"$meta": meta}}})

        pipeline.append(
            {
                "$project": {
                    "document_id": 1,
                    "workspace_id": 1,
                    "content": 1,
                    "page_number": 1,
                    "section_title": 1,
                    "score": 1,
                }
            }
        )
        return pipeline

    async def all_chunks_queryable(self, index_name: str, document_id, expected_chunks: int, probe_text: str) -> bool:
        """True once every chunk of a document can be returned through the vector index (see ReadinessMonitor)."""
        await self._indexes.require_queryable(index_name)
        limit = min(expected_chunks, 10_000)
        # Exact (ENN) search restricted to this document returns exactly the chunks that already have embeddings.
        stage = {
            "$vectorSearch": {
                "index": index_name,
                "path": "content",
                "query": self._query_value(probe_text),
                "exact": True,
                "limit": limit,
                "filter": {"document_id": document_id},
            }
        }
        hits = await self._run([stage, {"$project": {"_id": 1}}])
        return len(hits) >= limit

    # ---- stage builders ----

    def _query_value(self, text: str) -> Any:
        # Automated-embedding queries take natural-language text; Atlas embeds it with the index's model.
        return {"text": text} if self._settings.atlas_vector_query_as_object else text

    def _vector_stage(self, q: RetrievalQuery) -> dict[str, Any]:
        num_candidates = min(10_000, max(q.candidate_count, q.candidate_count * self._settings.num_candidates_multiplier))
        return {
            "$vectorSearch": {
                "index": q.vector_index,
                "path": "content",
                "query": self._query_value(q.question),
                "numCandidates": num_candidates,
                "limit": q.candidate_count,
                "filter": _vector_filter(q),
            }
        }

    def _text_stage(self, q: RetrievalQuery) -> dict[str, Any]:
        return {
            "$search": {
                "index": self._settings.atlas_search_index,
                "compound": {
                    "must": [{"text": {"query": q.question, "path": "content"}}],
                    "filter": _search_filters(q),
                },
            }
        }

    # ---- execution and error mapping ----

    async def _run(self, pipeline: Pipeline) -> list[dict]:
        try:
            cursor = await self._col.aggregate(pipeline)
            return await cursor.to_list()
        except OperationFailure as exc:
            raise _translate(exc) from exc


def _vector_filter(q: RetrievalQuery) -> dict[str, Any]:
    """MQL pre-filter for $vectorSearch. Every field here is declared as a "filter" field in the vector index."""
    clauses: list[dict[str, Any]] = [{"ready": True}, {"workspace_id": {"$in": q.workspace_ids}}]
    f = q.filters
    if f:
        if f.publication_year:
            bounds = {}
            if f.publication_year.min is not None:
                bounds["$gte"] = f.publication_year.min
            if f.publication_year.max is not None:
                bounds["$lte"] = f.publication_year.max
            if bounds:
                clauses.append({"metadata.publication_year": bounds})
        if f.document_types:
            clauses.append({"metadata.document_type": {"$in": f.document_types}})
        if f.tags:
            clauses.append({"metadata.tags": {"$in": f.tags}})
    return {"$and": clauses}


def _search_filters(q: RetrievalQuery) -> list[dict[str, Any]]:
    """The same filters as Atlas Search operators (token fields use `in`, numbers use `range`)."""
    clauses: list[dict[str, Any]] = [
        {"equals": {"path": "ready", "value": True}},
        {"in": {"path": "workspace_id", "value": q.workspace_ids}},
    ]
    f = q.filters
    if f:
        if f.publication_year:
            bounds: dict[str, Any] = {"path": "metadata.publication_year"}
            if f.publication_year.min is not None:
                bounds["gte"] = f.publication_year.min
            if f.publication_year.max is not None:
                bounds["lte"] = f.publication_year.max
            if len(bounds) > 1:
                clauses.append({"range": bounds})
        if f.document_types:
            clauses.append({"in": {"path": "metadata.document_type", "value": f.document_types}})
        if f.tags:
            clauses.append({"in": {"path": "metadata.tags", "value": f.tags}})
    return clauses


def _translate(exc: OperationFailure) -> ApiException:
    message = str((exc.details or {}).get("errmsg", exc))
    log.error("Atlas aggregation failed (code %s): %s", exc.code, message)
    lowered = message.lower()
    if "$rankfusion" in lowered:
        return ApiException.unavailable(
            "ATLAS_FEATURE_UNAVAILABLE",
            "Hybrid search needs $rankFusion, which this MongoDB deployment does not support (MongoDB 8.0+ required).",
            exc,
        )
    if "$rerank" in lowered:
        return ApiException.unavailable(
            "ATLAS_FEATURE_UNAVAILABLE",
            "Native reranking ($rerank) is not available: it needs an Atlas cluster on a supported MongoDB version "
            "with Native Reranking enabled in Atlas Project Settings.",
            exc,
        )
    if exc.code == 489 or "embedding" in lowered:
        return ApiException.unavailable(
            "EMBEDDING_UNAVAILABLE",
            "Atlas could not generate the query embedding (the embedding service may be rate-limited). Try again shortly.",
            exc,
        )
    if "$vectorsearch" in lowered or "$search" in lowered or "index" in lowered:
        return ApiException.unavailable(
            "SEARCH_REJECTED",
            "Atlas rejected the search query. Check the Atlas index definitions against the atlas/ directory.",
            exc,
        )
    return ApiException.unavailable("RETRIEVAL_FAILED", "The retrieval service is temporarily unavailable.", exc)


def _to_chunk(d: dict[str, Any]) -> RetrievedChunk:
    score = d.get("score")
    return RetrievedChunk(
        d["_id"],
        d["document_id"],
        d["workspace_id"],
        d["content"],
        d.get("page_number"),
        d.get("section_title"),
        float(score) if score is not None else None,
    )

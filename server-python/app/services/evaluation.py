"""Offline retrieval evaluation: labelled questions in, Recall@K / MRR / latency out.

Runs on a dedicated single-worker queue so it never blocks chat requests. Retrieval only; the LLM is not involved.
Stored document shape (collection retrieval_evaluations):
  {_id, name, created_by, workspace_id, status, configuration, cases[], results[], aggregate, failure_reason,
   created_at, started_at, completed_at}
"""

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from bson import ObjectId

from app.errors import ApiException
from app.evaluation import metrics
from app.models.ids import parse_object_id
from app.repositories.evaluations import EvaluationRepository
from app.retrieval.resolver import RetrievalRequestResolver
from app.retrieval.services import OptimizedRetrievalService
from app.schemas.requests import EvaluationRequest
from app.schemas.responses import (
    EvaluationAggregate,
    EvaluationCaseOut,
    EvaluationCaseResult,
    EvaluationConfigOut,
    EvaluationResponse,
)
from app.schemas.retrieval import Filters, Optimization, Reranking, RetrievalStrategy
from app.services.workspaces import WorkspaceService

log = logging.getLogger(__name__)


class EvaluationQueue:
    def __init__(self, maxsize: int):
        self._queue: asyncio.Queue[ObjectId] = asyncio.Queue(maxsize=maxsize)

    def submit(self, evaluation_id: ObjectId) -> None:
        try:
            self._queue.put_nowait(evaluation_id)
        except asyncio.QueueFull as exc:
            raise ApiException.unavailable(
                "EVALUATION_BUSY", "Too many evaluations are queued. Try again later.", exc
            ) from exc

    async def get(self) -> ObjectId:
        return await self._queue.get()

    def task_done(self) -> None:
        self._queue.task_done()


class EvaluationService:
    def __init__(
        self,
        evaluations: EvaluationRepository,
        workspaces: WorkspaceService,
        resolver: RetrievalRequestResolver,
        retrieval: OptimizedRetrievalService,
        queue: EvaluationQueue,
    ):
        self._evaluations, self._workspaces, self._resolver = evaluations, workspaces, resolver
        self._retrieval, self._queue = retrieval, queue

    async def submit(self, user_id: str, request: EvaluationRequest) -> EvaluationResponse:
        workspace = await self._workspaces.require_member(request.workspace_id, user_id)
        reranking = self._resolver.reranking(request.reranking)
        self._resolver.filters(request.filters)
        config = self._retrieval.resolve_configuration(request.embedding_configuration, None)

        cases = []
        for c in request.cases:
            docs, chunks = c.expected_document_ids or [], c.expected_chunk_ids or []
            if not docs and not chunks:
                raise ApiException.bad_request(
                    "Every case needs at least one expectedDocumentIds or expectedChunkIds entry."
                )
            cases.append({"question": c.question, "expected_document_ids": docs, "expected_chunk_ids": chunks})

        doc = {
            "_id": ObjectId(),
            "name": request.name,
            "created_by": user_id,
            "workspace_id": workspace.id,
            "status": "PENDING",
            "configuration": {
                "strategy": self._resolver.strategy(request.retrieval_strategy).value,
                "reranking": request.reranking.model_dump(by_alias=True, exclude_none=True) if request.reranking else None,
                "filters": request.filters.model_dump(by_alias=True, exclude_none=True) if request.filters else None,
                "embedding_configuration": config.id,
                "k": reranking.final_result_count,
            },
            "cases": cases,
            "results": [],
            "aggregate": None,
            "failure_reason": None,
            "created_at": datetime.now(UTC),
            "started_at": None,
            "completed_at": None,
        }
        await self._evaluations.insert(doc)
        try:
            self._queue.submit(doc["_id"])
        except ApiException:
            await self._evaluations.delete(doc["_id"])
            raise
        return to_response(doc)

    async def get(self, user_id: str, evaluation_id: str) -> EvaluationResponse:
        doc = await self._evaluations.find(parse_object_id(evaluation_id, "Evaluation"))
        if doc is None:
            raise ApiException.not_found("Evaluation")
        if doc["created_by"] != user_id:
            raise ApiException.forbidden("You do not have access to this evaluation.")
        return to_response(doc)

    async def list_evaluations(self, user_id: str) -> list[EvaluationResponse]:
        return [to_response(d) for d in await self._evaluations.list_for_user(user_id)]


class EvaluationRunner:
    def __init__(
        self,
        evaluations: EvaluationRepository,
        workspaces: WorkspaceService,
        retrieval_factory: Callable[[], OptimizedRetrievalService],
    ):
        self._evaluations, self._workspaces, self._retrieval_factory = evaluations, workspaces, retrieval_factory

    async def run(self, evaluation_id: ObjectId) -> None:
        doc = await self._evaluations.find(evaluation_id)
        if doc is None:
            return
        started = datetime.now(UTC)
        await self._evaluations.update(evaluation_id, {"status": "RUNNING", "started_at": started})
        try:
            # Re-check access at run time: membership may have changed since the run was queued.
            scope = await self._workspaces.resolve_scope(
                doc["created_by"], str(doc["workspace_id"]), allow_all_accessible=False
            )
            results = [await self._evaluate_case(c, scope, doc["configuration"]) for c in doc["cases"]]
            aggregate = aggregate_results(results)
            failed = aggregate["evaluated_cases"] == 0
            await self._evaluations.update(
                evaluation_id,
                {
                    "status": "FAILED" if failed else "COMPLETED",
                    "results": results,
                    "aggregate": aggregate,
                    "failure_reason": "Every case failed; see per-case errors." if failed else None,
                    "completed_at": datetime.now(UTC),
                },
            )
        except Exception as exc:
            log.exception("Evaluation %s failed", evaluation_id)
            reason = exc.message if isinstance(exc, ApiException) else "The evaluation failed unexpectedly."
            await self._evaluations.update(
                evaluation_id, {"status": "FAILED", "failure_reason": reason, "completed_at": datetime.now(UTC)}
            )

    async def _evaluate_case(self, case: dict, scope: list[ObjectId], cfg: dict) -> dict[str, Any]:
        try:
            started = time.perf_counter()
            outcome = await self._retrieval_factory().retrieve(
                case["question"],
                scope,
                RetrievalStrategy(cfg["strategy"]),
                Reranking.model_validate(cfg["reranking"]) if cfg.get("reranking") else None,
                Filters.model_validate(cfg["filters"]) if cfg.get("filters") else None,
                Optimization(embeddingConfiguration=cfg["embedding_configuration"]),
            )
            latency_ms = (time.perf_counter() - started) * 1000
            chunk_ids = [str(p.chunk_id) for p in outcome.passages]
            doc_ids = [str(p.document_id) for p in outcome.passages]
            expected_docs, expected_chunks = case["expected_document_ids"], case["expected_chunk_ids"]
            return {
                "question": case["question"],
                "retrieved_chunk_ids": chunk_ids,
                "retrieved_document_ids": doc_ids,
                "recall_at_k": metrics.recall_at_k(expected_docs, expected_chunks, chunk_ids, doc_ids, cfg["k"]),
                "reciprocal_rank": metrics.reciprocal_rank(expected_docs, expected_chunks, chunk_ids, doc_ids),
                "latency_ms": latency_ms,
                "error": None,
            }
        except Exception as exc:
            log.warning("Evaluation case failed: %s", exc)
            return {
                "question": case["question"],
                "retrieved_chunk_ids": [],
                "retrieved_document_ids": [],
                "recall_at_k": None,
                "reciprocal_rank": None,
                "latency_ms": None,
                "error": exc.message if isinstance(exc, ApiException) else "Retrieval failed.",
            }


def aggregate_results(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregates only cases that ran; failed cases are counted separately, never scored as zero."""
    ok = [r for r in results if r["error"] is None]
    if not ok:
        return {
            "evaluated_cases": 0,
            "failed_cases": len(results),
            "mean_recall_at_k": None,
            "mrr": None,
            "average_latency_ms": None,
            "p95_latency_ms": None,
        }
    latencies = [r["latency_ms"] for r in ok]
    return {
        "evaluated_cases": len(ok),
        "failed_cases": len(results) - len(ok),
        "mean_recall_at_k": metrics.mean([r["recall_at_k"] for r in ok]),
        "mrr": metrics.mean([r["reciprocal_rank"] for r in ok]),
        "average_latency_ms": metrics.mean(latencies),
        "p95_latency_ms": metrics.percentile(latencies, 95),
    }


async def evaluation_worker(queue: EvaluationQueue, runner: EvaluationRunner) -> None:
    while True:
        evaluation_id = await queue.get()
        try:
            await runner.run(evaluation_id)
        except Exception:
            log.exception("Unexpected evaluation worker error for %s", evaluation_id)
        finally:
            queue.task_done()


def to_response(d: dict[str, Any]) -> EvaluationResponse:
    cfg = d["configuration"]
    return EvaluationResponse(
        id=str(d["_id"]),
        name=d["name"],
        created_by=d["created_by"],
        workspace_id=str(d["workspace_id"]),
        status=d["status"],
        configuration=EvaluationConfigOut(
            strategy=cfg["strategy"],
            reranking=cfg.get("reranking"),
            filters=cfg.get("filters"),
            embedding_configuration=cfg["embedding_configuration"],
            k=cfg["k"],
        ),
        cases=[EvaluationCaseOut(**c) for c in d["cases"]],
        results=[EvaluationCaseResult(**r) for r in d.get("results", [])],
        aggregate=EvaluationAggregate(**d["aggregate"]) if d.get("aggregate") else None,
        failure_reason=d.get("failure_reason"),
        created_at=d["created_at"],
        started_at=d.get("started_at"),
        completed_at=d.get("completed_at"),
    )

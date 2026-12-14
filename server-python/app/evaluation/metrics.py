"""Offline retrieval metrics. They need relevance labels, so they exist only for evaluation runs, never for a single
chat question.

Labels may name documents and/or chunks. Each distinct labelled item is one "expected item". A retrieved chunk
satisfies its own chunk label and its parent document's label.
"""

import math
from collections.abc import Collection, Sequence


def recall_at_k(
    expected_documents: Collection[str],
    expected_chunks: Collection[str],
    retrieved_chunks: Sequence[str],
    retrieved_documents: Sequence[str],
    k: int,
) -> float:
    """Fraction of expected items found within the first k retrieved chunks."""
    docs, chunks = set(expected_documents), set(expected_chunks)
    expected = len(docs) + len(chunks)
    if expected == 0:
        raise ValueError("At least one expected document or chunk id is required")
    top_chunks, top_docs = retrieved_chunks[:k], retrieved_documents[:k]
    found = len(chunks & set(top_chunks)) + len(docs & set(top_docs))
    return found / expected


def reciprocal_rank(
    expected_documents: Collection[str],
    expected_chunks: Collection[str],
    retrieved_chunks: Sequence[str],
    retrieved_documents: Sequence[str],
) -> float:
    """1 / rank of the first relevant retrieved chunk (1-based), or 0 if none is relevant."""
    docs, chunks = set(expected_documents), set(expected_chunks)
    for i, (chunk_id, doc_id) in enumerate(zip(retrieved_chunks, retrieved_documents, strict=True)):
        if chunk_id in chunks or doc_id in docs:
            return 1.0 / (i + 1)
    return 0.0


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else math.nan


def percentile(values: Sequence[float], p: float) -> float:
    """Nearest-rank percentile (p in (0, 100])."""
    if not values:
        return math.nan
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100.0 * len(ordered)))
    return ordered[rank - 1]

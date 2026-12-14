import math

import pytest

from app.evaluation import metrics
from app.services.evaluation import aggregate_results

CHUNKS = ["c1", "c2", "c3", "c4"]
DOCS = ["dA", "dB", "dA", "dC"]


def test_recall_counts_expected_items_found_within_k():
    # expected: docs dA, dC and chunk c2 -> 3 items
    assert metrics.recall_at_k(["dA", "dC"], ["c2"], CHUNKS, DOCS, 2) == pytest.approx(2 / 3)
    assert metrics.recall_at_k(["dA", "dC"], ["c2"], CHUNKS, DOCS, 4) == 1.0


def test_several_chunks_of_one_labelled_document_count_once():
    assert metrics.recall_at_k(["dA"], [], CHUNKS, DOCS, 4) == 1.0


def test_recall_edge_cases():
    assert metrics.recall_at_k(["dZ"], [], CHUNKS, DOCS, 10) == 0.0
    with pytest.raises(ValueError):
        metrics.recall_at_k([], [], CHUNKS, DOCS, 3)


def test_reciprocal_rank():
    assert metrics.reciprocal_rank(["dC"], [], CHUNKS, DOCS) == 0.25
    assert metrics.reciprocal_rank([], ["c2"], CHUNKS, DOCS) == 0.5
    assert metrics.reciprocal_rank(["dA"], [], CHUNKS, DOCS) == 1.0
    assert metrics.reciprocal_rank(["dZ"], [], CHUNKS, DOCS) == 0.0


def test_mean_and_nearest_rank_percentile():
    assert metrics.mean([1.0, 0.5, 0.0]) == 0.5
    latencies = [float(x) for x in range(10, 101, 10)]
    assert metrics.percentile(latencies, 95) == 100.0  # ceil(0.95 * 10) = 10th value
    assert metrics.percentile(latencies, 50) == 50.0
    assert metrics.percentile([7.0], 95) == 7.0
    assert math.isnan(metrics.percentile([], 95))


def test_failed_cases_are_counted_separately_and_never_scored_as_zero():
    ok = {"error": None, "recall_at_k": 1.0, "reciprocal_rank": 0.5, "latency_ms": 10.0}
    failed = {"error": "boom", "recall_at_k": None, "reciprocal_rank": None, "latency_ms": None}
    agg = aggregate_results([ok, failed])
    assert (agg["evaluated_cases"], agg["failed_cases"], agg["mean_recall_at_k"], agg["mrr"]) == (1, 1, 1.0, 0.5)
    assert aggregate_results([failed])["mean_recall_at_k"] is None

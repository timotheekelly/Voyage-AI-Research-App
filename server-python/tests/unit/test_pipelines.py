"""Pipeline shape tests: verify the Atlas aggregation we generate, without needing Atlas."""

import json

import pytest
from bson import ObjectId

from app.config import Settings
from app.errors import ApiException
from app.retrieval.atlas import AtlasChunkSearch
from app.retrieval.resolver import RetrievalRequestResolver
from app.retrieval.types import RetrievalQuery
from app.schemas.retrieval import Filters, Reranking, RetrievalStrategy, YearRange

WS1, WS2 = ObjectId(), ObjectId()
settings = Settings(mongodb_uri="mongodb://unused")
search = AtlasChunkSearch({"document_chunks": None}, settings, None)  # building pipelines never touches the database


def query(strategy: RetrievalStrategy, rerank: bool = False, filters: Filters | None = None) -> RetrievalQuery:
    return RetrievalQuery("reactor AP1000", [WS1, WS2], strategy, rerank, filters, 30, 5, "chunk_vector_index")


def stage_names(pipeline) -> list[str]:
    return [next(iter(s)) for s in pipeline]


def test_vector_uses_autoembed_query_text_and_authorizes_inside_the_stage():
    pipeline = search.build_pipeline(query(RetrievalStrategy.VECTOR))
    stage = pipeline[0]["$vectorSearch"]
    assert (stage["index"], stage["path"], stage["query"]) == ("chunk_vector_index", "content", "reactor AP1000")
    assert (stage["limit"], stage["numCandidates"]) == (30, 300)
    assert "queryVector" not in stage  # text query: Atlas embeds it, the app does not
    assert {"workspace_id": {"$in": [WS1, WS2]}} in stage["filter"]["$and"]
    assert {"ready": True} in stage["filter"]["$and"]
    assert "$match" not in stage_names(pipeline)  # no post-filtering


def test_query_can_be_sent_as_an_object_if_the_deployment_expects_it():
    obj = AtlasChunkSearch({"document_chunks": None}, Settings(mongodb_uri="x", atlas_vector_query_as_object=True), None)
    assert obj.build_pipeline(query(RetrievalStrategy.VECTOR))[0]["$vectorSearch"]["query"] == {"text": "reactor AP1000"}


def test_text_uses_search_with_lexical_operator_and_filter_clauses():
    pipeline = search.build_pipeline(query(RetrievalStrategy.TEXT))
    compound = pipeline[0]["$search"]["compound"]
    assert pipeline[0]["$search"]["index"] == "chunk_text_index"
    assert compound["must"] == [{"text": {"query": "reactor AP1000", "path": "content"}}]
    assert {"in": {"path": "workspace_id", "value": [WS1, WS2]}} in compound["filter"]
    assert pipeline[1] == {"$limit": 30}
    assert {"$addFields": {"score": {"$meta": "searchScore"}}} in pipeline


def test_hybrid_is_native_rank_fusion_over_both_pipelines_each_scoped():
    pipeline = search.build_pipeline(query(RetrievalStrategy.HYBRID))
    fusion = pipeline[0]["$rankFusion"]
    pipelines = fusion["input"]["pipelines"]
    assert list(pipelines) == ["vector", "text"]
    assert "$vectorSearch" in pipelines["vector"][0] and "$search" in pipelines["text"][0]
    assert json.dumps(pipelines, default=str).count('"workspace_id"') == 2  # scoped in BOTH input pipelines
    assert fusion["combination"]["weights"] == {"vector": 1.0, "text": 1.0}
    assert "$rerank" not in stage_names(pipeline)


def test_rerank_runs_after_the_first_stage_not_inside_rank_fusion():
    pipeline = search.build_pipeline(query(RetrievalStrategy.HYBRID, rerank=True))
    names = stage_names(pipeline)
    assert names.index("$rerank") > names.index("$rankFusion")
    rerank = pipeline[names.index("$rerank")]["$rerank"]
    assert rerank == {"query": {"text": "reactor AP1000"}, "path": "content", "numDocsToRerank": 30, "model": "rerank-2.5"}
    assert "$rerank" not in json.dumps(pipeline[0], default=str)


def test_metadata_filters_are_applied_inside_every_retrieval_stage():
    filters = Filters(publicationYear=YearRange(min=2020, max=2026), documentTypes=["academic-paper"], tags=["energy"])
    clauses = search.build_pipeline(query(RetrievalStrategy.VECTOR, filters=filters))[0]["$vectorSearch"]["filter"]["$and"]
    assert {"metadata.publication_year": {"$gte": 2020, "$lte": 2026}} in clauses
    assert {"metadata.document_type": {"$in": ["academic-paper"]}} in clauses
    assert {"metadata.tags": {"$in": ["energy"]}} in clauses

    text = search.build_pipeline(query(RetrievalStrategy.TEXT, filters=filters))[0]["$search"]["compound"]["filter"]
    assert {"range": {"path": "metadata.publication_year", "gte": 2020, "lte": 2026}} in text
    assert {"in": {"path": "metadata.tags", "value": ["energy"]}} in text

    hybrid = json.dumps(search.build_pipeline(query(RetrievalStrategy.HYBRID, filters=filters))[0], default=str)
    assert hybrid.count("metadata.document_type") == 2


def test_open_ended_year_range_only_emits_the_bound_given():
    filters = Filters(publicationYear=YearRange(min=2022))
    clauses = search.build_pipeline(query(RetrievalStrategy.VECTOR, filters=filters))[0]["$vectorSearch"]["filter"]["$and"]
    assert {"metadata.publication_year": {"$gte": 2022}} in clauses


# ---- request resolution ----

resolver = RetrievalRequestResolver(settings)


def test_defaults_to_hybrid_without_reranking():
    assert resolver.strategy(None) is RetrievalStrategy.HYBRID
    r = resolver.reranking(None)
    assert (r.enabled, r.candidate_count, r.final_result_count) == (False, 30, 5)
    assert resolver.reranking(Reranking(enabled=True)).candidate_count == 30


@pytest.mark.parametrize(
    "bad",
    [
        Reranking(enabled=True, candidateCount=10, finalResultCount=20),
        Reranking(enabled=False, candidateCount=5, finalResultCount=9),
    ],
)
def test_invalid_reranking_counts_are_rejected_even_when_disabled(bad):
    with pytest.raises(ApiException) as err:
        resolver.reranking(bad)
    assert err.value.status_code == 400


def test_candidate_count_is_capped_by_configuration():
    capped = RetrievalRequestResolver(Settings(mongodb_uri="mongodb://unused", max_candidate_count=100))
    with pytest.raises(ApiException) as err:
        capped.reranking(Reranking(enabled=True, candidateCount=500, finalResultCount=5))
    assert err.value.status_code == 400


def test_filters_reject_inverted_year_range_and_treat_empty_as_none():
    with pytest.raises(ApiException):
        resolver.filters(Filters(publicationYear=YearRange(min=2026, max=2020)))
    assert resolver.filters(Filters(documentTypes=[], tags=[])) is None
    assert resolver.filters(None) is None

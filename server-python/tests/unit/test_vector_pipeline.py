from app.config import Settings
from app.database import CHUNKS
from app.retrieval.vector_search import VectorSearch


def search(**overrides) -> VectorSearch:
    settings = Settings(mongodb_uri="mongodb://localhost", **overrides)
    # Building a pipeline touches neither the database nor the index service, so stand-ins are enough.
    return VectorSearch({CHUNKS: None}, settings, None)  # type: ignore[arg-type]


def test_pipeline_queries_with_plain_text_and_only_searches_ready_chunks():
    stage = search().build_pipeline("What is fission?")[0]["$vectorSearch"]
    assert stage["index"] == "chunk_vector_index" and stage["path"] == "content"
    assert stage["query"] == "What is fission?"  # automated embedding: Atlas embeds the text, not the application
    assert stage["filter"] == {"ready": True}
    assert (stage["limit"], stage["numCandidates"]) == (5, 100)


def test_query_can_be_sent_as_an_object_for_deployments_that_expect_it():
    stage = search(atlas_vector_query_as_object=True).build_pipeline("q")[0]["$vectorSearch"]
    assert stage["query"] == {"text": "q"}


def test_candidates_never_fall_below_the_result_limit():
    stage = search(retrieval_limit=50, vector_num_candidates=10).build_pipeline("q")[0]["$vectorSearch"]
    assert stage["numCandidates"] == 50


def test_pipeline_returns_the_score_and_the_fields_needed_for_citations():
    pipeline = search().build_pipeline("q")
    assert pipeline[1] == {"$addFields": {"score": {"$meta": "vectorSearchScore"}}}
    assert set(pipeline[2]["$project"]) == {"document_id", "content", "page_number", "section_title", "score"}

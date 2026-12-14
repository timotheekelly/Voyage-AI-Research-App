import pytest
from bson import ObjectId

from app.errors import ApiException
from app.repositories.conversations import ConversationRepository
from app.retrieval.types import RetrievalOutcome
from app.schemas.retrieval import RetrievalStrategy

pytestmark = pytest.mark.integration


async def chat(api, version, body):
    return await api.post(f"/api/{version}/chat", json=body)


# ---- V1 ----


async def test_v1_returns_verified_citations_and_persists_the_conversation(api, fixtures, search, llm):
    ws = await api.create_workspace()
    doc = await fixtures.save_document(ws, "Nuclear Energy Review")
    search.passages = fixtures.passages_for(doc)
    llm.answer = "Nuclear provides baseload [2]. Invented source [9]."

    response = await chat(api, "v1", {"question": "What are the findings?", "workspaceId": ws})
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Nuclear provides baseload [1]. Invented source."
    assert len(body["citations"]) == 1
    citation = body["citations"][0]
    assert (citation["reference"], citation["documentId"], citation["title"], citation["pageNumber"]) == (
        1,
        str(doc.id),
        "Nuclear Energy Review",
        7,
    )
    assert citation["chunkId"] == str(search.passages[1].chunk_id) and citation["passage"] == "Passage text 1."
    assert citation["excerpt"] == "Passage text 1."
    assert body["retrieval"] == {"strategy": "vector", "rerankingEnabled": False, "candidateCount": 2, "finalResultCount": 2}
    assert "diagnostics" not in body
    query = search.queries[-1]
    assert query.strategy is RetrievalStrategy.VECTOR and query.workspace_ids == [ObjectId(ws)]

    # persisted: two messages, the assistant one carrying its citations
    conversation = (await api.get(f"/api/v1/conversations/{body['conversationId']}")).json()
    assert [m["role"] for m in conversation["messages"]] == ["USER", "ASSISTANT"]
    assert conversation["messages"][1]["citations"][0]["title"] == "Nuclear Energy Review"

    # continuing appends rather than creating a new conversation
    follow_up = await chat(api, "v1", {"question": "And more?", "workspaceId": ws, "conversationId": body["conversationId"]})
    assert follow_up.json()["conversationId"] == body["conversationId"]
    assert len((await api.get(f"/api/v1/conversations/{body['conversationId']}")).json()["messages"]) == 4
    listed = (await api.get("/api/v2/conversations", params={"workspaceId": ws})).json()
    assert len(listed) == 1 and "messages" not in listed[0]


async def test_conversations_are_private_and_deletable(make_api):
    owner, other = make_api(), make_api()
    ws = await owner.create_workspace()
    created = await owner.post("/api/v1/conversations", json={"workspaceId": ws, "title": "Mine"})
    assert created.status_code == 201 and created.json()["title"] == "Mine"
    cid = created.json()["id"]
    assert (await other.get(f"/api/v1/conversations/{cid}")).status_code == 403
    assert (await other.delete(f"/api/v1/conversations/{cid}")).status_code == 403
    assert (await owner.delete(f"/api/v1/conversations/{cid}")).status_code == 204
    assert (await owner.get(f"/api/v1/conversations/{cid}")).status_code == 404


@pytest.mark.parametrize(
    "extra",
    [
        {"retrievalStrategy": "text"},
        {"reranking": {"enabled": True}},
        {"filters": {}},
        {"optimization": {}},
        {"userId": "someone-else"},
    ],
)
async def test_v1_rejects_settings_from_later_versions(api, search, extra):
    ws = await api.create_workspace()
    response = await chat(api, "v1", {"question": "q", "workspaceId": ws, **extra})
    assert response.status_code == 400 and response.json()["error"] == "MALFORMED_REQUEST"
    assert search.queries == []


async def test_v1_requires_a_workspace_and_a_valid_question(api):
    assert (await chat(api, "v1", {"question": "q"})).json()["error"] == "VALIDATION_FAILED"
    assert (await chat(api, "v1", {"workspaceId": "w"})).status_code == 400
    assert (await chat(api, "v1", {"question": "x" * 4001, "workspaceId": "w"})).status_code == 400


# ---- V2 ----


async def test_v2_selects_the_requested_strategy_and_defaults_to_hybrid(api, fixtures, search):
    ws = await api.create_workspace()
    search.passages = fixtures.passages_for(await fixtures.save_document(ws))
    for value, expected in [
        ("vector", RetrievalStrategy.VECTOR),
        ("text", RetrievalStrategy.TEXT),
        ("hybrid", RetrievalStrategy.HYBRID),
    ]:
        response = await chat(api, "v2", {"question": "AP1000", "workspaceId": ws, "retrievalStrategy": value})
        assert response.status_code == 200 and response.json()["retrieval"]["strategy"] == value
        assert search.queries[-1].strategy is expected and search.queries[-1].rerank is False
    assert (await chat(api, "v2", {"question": "q", "workspaceId": ws})).status_code == 200
    assert search.queries[-1].strategy is RetrievalStrategy.HYBRID
    assert (await chat(api, "v2", {"question": "q", "workspaceId": ws, "retrievalStrategy": "bogus"})).status_code == 400
    assert (await chat(api, "v2", {"question": "q", "workspaceId": ws, "reranking": {"enabled": True}})).status_code == 400


# ---- V3 ----


async def test_v3_passes_reranking_configuration_and_validates_it(api, fixtures, search):
    ws = await api.create_workspace()
    search.passages = fixtures.passages_for(await fixtures.save_document(ws))
    ok = await chat(
        api,
        "v3",
        {
            "question": "q",
            "workspaceId": ws,
            "retrievalStrategy": "hybrid",
            "reranking": {"enabled": True, "candidateCount": 30, "finalResultCount": 5},
        },
    )
    assert ok.status_code == 200 and ok.json()["retrieval"]["rerankingEnabled"] is True
    q = search.queries[-1]
    assert (q.rerank, q.candidate_count, q.final_count) == (True, 30, 5)

    off = await chat(
        api,
        "v3",
        {"question": "q", "workspaceId": ws, "reranking": {"enabled": False, "candidateCount": 20, "finalResultCount": 4}},
    )
    assert off.json()["retrieval"]["rerankingEnabled"] is False
    q = search.queries[-1]
    assert (q.rerank, q.final_count) == (False, 4)

    calls = len(search.queries)
    for bad in [
        {"enabled": True, "candidateCount": 10, "finalResultCount": 20},
        {"enabled": True, "candidateCount": 0, "finalResultCount": 1},
        {"enabled": True, "candidateCount": 10, "finalResultCount": -1},
        {"enabled": True, "candidateCount": 5000, "finalResultCount": 5},
    ]:
        assert (await chat(api, "v3", {"question": "q", "workspaceId": ws, "reranking": bad})).status_code == 400
    assert len(search.queries) == calls  # rejected before searching


# ---- authorization in every version ----


async def test_every_version_enforces_workspace_authorization_before_retrieving(make_api, search):
    owner, intruder = make_api(), make_api()
    ws = await owner.create_workspace("Private")
    for version in ["v1", "v2", "v3", "v4", "v5"]:
        response = await chat(intruder, version, {"question": "q", "workspaceId": ws})
        assert response.status_code == 403 and response.json()["error"] == "FORBIDDEN"
    assert (await chat(owner, "v1", {"question": "q", "workspaceId": "000000000000000000000000"})).status_code == 404
    assert search.queries == []


# ---- V4 ----


async def test_v4_tenant_isolation_scopes_retrieval_to_accessible_workspaces_inside_the_query(
    make_api, fixtures, search, llm
):
    user, stranger = make_api(), make_api()
    mine1, mine2 = await user.create_workspace("Mine 1"), await user.create_workspace("Mine 2")
    theirs = await stranger.create_workspace("Theirs")
    search.passages = fixtures.passages_for(await fixtures.save_document(mine1))

    assert (await chat(user, "v4", {"question": "q"})).status_code == 200  # no workspaceId: all of MY workspaces
    assert set(search.queries[-1].workspace_ids) == {ObjectId(mine1), ObjectId(mine2)}
    assert ObjectId(theirs) not in search.queries[-1].workspace_ids

    assert (await chat(user, "v4", {"question": "q", "workspaceId": theirs})).status_code == 403
    assert (await chat(stranger, "v4", {"question": "q"})).status_code == 200
    assert search.queries[-1].workspace_ids == [ObjectId(theirs)]
    assert (await chat(make_api(), "v4", {"question": "q"})).status_code == 400  # no workspaces: explicit error


async def test_v4_passes_metadata_filters_and_validates_them(api, fixtures, search):
    ws = await api.create_workspace()
    search.passages = fixtures.passages_for(await fixtures.save_document(ws))
    ok = await chat(
        api,
        "v4",
        {
            "question": "recent research",
            "workspaceId": ws,
            "retrievalStrategy": "hybrid",
            "reranking": {"enabled": True, "candidateCount": 30, "finalResultCount": 5},
            "filters": {
                "publicationYear": {"min": 2020, "max": 2026},
                "documentTypes": ["academic-paper"],
                "tags": ["energy"],
            },
        },
    )
    assert ok.status_code == 200
    f = search.queries[-1].filters
    assert (f.publication_year.min, f.publication_year.max, f.document_types, f.tags) == (
        2020,
        2026,
        ["academic-paper"],
        ["energy"],
    )

    assert (await chat(api, "v4", {"question": "q", "workspaceId": ws, "filters": {}})).status_code == 200
    assert search.queries[-1].filters is None
    inverted = {"publicationYear": {"min": 2026, "max": 2020}}
    assert (await chat(api, "v4", {"question": "q", "workspaceId": ws, "filters": inverted})).status_code == 400
    assert (await chat(api, "v3", {"question": "q", "workspaceId": ws, "filters": {}})).status_code == 400  # not a V3 field


async def test_retrieval_options_list_only_values_from_accessible_workspaces(make_api, fixtures):
    user = make_api()
    ws = await user.create_workspace()
    await fixtures.save_document(ws, tags=["energy"], document_type="academic-paper")
    hidden = await make_api().create_workspace("Other")
    await fixtures.save_document(hidden, "Hidden", tags=["secret"], document_type="classified")
    body = (await user.get("/api/v4/retrieval/options")).json()
    assert body == {"documentTypes": ["academic-paper"], "tags": ["energy"]}


# ---- V5 ----


async def test_v5_returns_only_measured_diagnostics_when_requested(api, fixtures, search):
    ws = await api.create_workspace()
    search.passages = fixtures.passages_for(await fixtures.save_document(ws))
    request = {
        "question": "q",
        "workspaceId": ws,
        "retrievalStrategy": "hybrid",
        "reranking": {"enabled": True, "candidateCount": 30, "finalResultCount": 5},
        "filters": {},
        "optimization": {"embeddingConfiguration": "default", "quantization": "none", "diagnosticsEnabled": True},
    }
    d = (await chat(api, "v5", request)).json()["diagnostics"]
    assert d["retrievalLatencyMs"] == 12 and d["candidateCount"] == 2 and d["finalPassageCount"] == 2
    assert d["strategy"] == "hybrid" and isinstance(d["totalLatencyMs"], int) and isinstance(d["generationLatencyMs"], int)
    assert not {"rerankingLatencyMs", "recallAtK", "mrr"} & d.keys()  # not measurable / needs relevance labels

    request["optimization"]["diagnosticsEnabled"] = False
    assert "diagnostics" not in (await chat(api, "v5", request)).json()


async def test_v5_rejects_unsupported_configurations_and_lists_supported_ones(api, search):
    ws = await api.create_workspace()
    for opt in [{"embeddingConfiguration": "my-own-model"}, {"quantization": "binary"}]:
        assert (await chat(api, "v5", {"question": "q", "workspaceId": ws, "optimization": opt})).status_code == 400
    assert search.queries == []
    configs = (await api.get("/api/v5/retrieval/configurations")).json()
    assert configs[0]["id"] == "default" and configs[0]["embeddingModel"] == "voyage-4"
    assert configs[0]["requiresReindex"] is False and configs[0]["available"] is False  # no Atlas indexes in this database


# ---- failure behaviour ----


async def test_no_retrieved_passages_yields_an_honest_notice_without_calling_the_model(api, search, llm):
    ws = await api.create_workspace()
    response = await chat(api, "v1", {"question": "unanswerable", "workspaceId": ws})
    body = response.json()
    assert response.status_code == 200 and body["citations"] == [] and "can't answer it reliably" in body["answer"]
    assert body["retrieval"]["candidateCount"] == 0 and llm.calls == 0


async def test_retrieval_failure_returns_503_without_fabricating_an_answer_or_persisting(app, api, search):
    ws = await api.create_workspace()
    search.error = ApiException.unavailable("MISSING_INDEX", "The Atlas index 'x' does not exist.")
    response = await chat(api, "v1", {"question": "q", "workspaceId": ws})
    body = response.json()
    assert response.status_code == 503 and (body["status"], body["error"], body["path"]) == (
        503,
        "MISSING_INDEX",
        "/api/v1/chat",
    )
    assert "answer" not in body
    assert await ConversationRepository(app.state.db).list_for_user(api.user) == []


async def test_llm_failure_returns_503_and_persists_nothing(app, api, fixtures, search, llm):
    ws = await api.create_workspace()
    search.passages = fixtures.passages_for(await fixtures.save_document(ws))
    llm.error = ApiException.unavailable("LLM_UNAVAILABLE", "The language model is temporarily unavailable.")
    response = await chat(api, "v2", {"question": "q", "workspaceId": ws})
    assert response.status_code == 503 and response.json()["error"] == "LLM_UNAVAILABLE"
    assert await ConversationRepository(app.state.db).list_for_user(api.user) == []


async def test_unexpected_failures_return_a_generic_500_without_leaking_details(api, search):
    ws = await api.create_workspace()
    search.error = RuntimeError("secret connection string mongodb://admin:hunter2@host")
    response = await chat(api, "v1", {"question": "q", "workspaceId": ws})
    assert response.status_code == 500
    assert response.json()["message"] == "An unexpected error occurred." and "hunter2" not in response.text


def test_outcome_type_is_what_the_fake_returns():
    assert RetrievalOutcome.__dataclass_fields__.keys() >= {"passages", "candidate_count", "retrieval_ms"}

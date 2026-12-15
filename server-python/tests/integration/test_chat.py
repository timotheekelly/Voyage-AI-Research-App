import pytest

from app.errors import ApiException
from app.services.chat import INSUFFICIENT_CONTEXT

pytestmark = pytest.mark.integration


async def test_answers_with_citations_resolved_from_retrieved_chunks(api, search, llm, fixtures):
    doc = await fixtures.save_document("Nuclear Energy Review")
    search.passages = fixtures.passages_for(doc)
    llm.answer = "Nuclear power is low-carbon [2]. It is also reliable [9]."  # [9] is invented

    response = await api.post("/api/v1/chat", json={"question": "What are the main findings?"})

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Nuclear power is low-carbon [1]. It is also reliable."
    assert set(body) == {"conversationId", "answer", "citations"}  # no retrieval or diagnostics in Part 1
    (citation,) = body["citations"]
    assert (citation["reference"], citation["title"], citation["pageNumber"]) == (1, "Nuclear Energy Review", 7)
    assert citation["passage"] == "Passage text 1." and citation["chunkId"] == str(search.passages[1].chunk_id)
    assert search.questions == ["What are the main findings?"]


async def test_conversation_is_persisted_and_can_be_continued(api, search, llm, fixtures):
    search.passages = fixtures.passages_for(await fixtures.save_document("Doc"))
    first = (await api.post("/api/v1/chat", json={"question": "First question?"})).json()
    again = await api.post("/api/v1/chat", json={"question": "Second question?", "conversationId": first["conversationId"]})
    assert again.json()["conversationId"] == first["conversationId"]

    conversation = (await api.get(f"/api/v1/conversations/{first['conversationId']}")).json()
    assert [m["role"] for m in conversation["messages"]] == ["USER", "ASSISTANT", "USER", "ASSISTANT"]
    assert conversation["title"] == "First question?" and conversation["messages"][1]["citations"]

    assert first["conversationId"] in [c["id"] for c in (await api.get("/api/v1/conversations")).json()]
    assert (await api.delete(f"/api/v1/conversations/{first['conversationId']}")).status_code == 204
    assert (await api.get(f"/api/v1/conversations/{first['conversationId']}")).status_code == 404


async def test_no_retrieved_passages_gives_a_fixed_notice_without_calling_the_llm(api, search, llm):
    body = (await api.post("/api/v1/chat", json={"question": "Anything?"})).json()
    assert body["answer"] == INSUFFICIENT_CONTEXT and body["citations"] == []
    assert llm.calls == 0


async def test_failures_return_errors_and_never_a_made_up_answer(api, search, llm, fixtures):
    search.passages = fixtures.passages_for(await fixtures.save_document("Doc"))
    llm.error = ApiException.unavailable("LLM_UNAVAILABLE", "The language model is temporarily unavailable.")
    response = await api.post("/api/v1/chat", json={"question": "Q?"})
    assert (response.status_code, response.json()["error"]) == (503, "LLM_UNAVAILABLE")

    llm.error, search.error = None, ApiException.unavailable("MISSING_INDEX", "Index missing.")
    response = await api.post("/api/v1/chat", json={"question": "Q?"})
    assert (response.status_code, response.json()["error"]) == (503, "MISSING_INDEX")


async def test_invalid_requests_are_rejected(api, search):
    assert (await api.post("/api/v1/chat", json={"question": "   "})).status_code == 400
    unsupported = await api.post("/api/v1/chat", json={"question": "Q?", "retrievalStrategy": "hybrid"})
    assert (unsupported.status_code, unsupported.json()["error"]) == (400, "MALFORMED_REQUEST")
    assert (await api.post("/api/v1/chat", json={"question": "Q?", "conversationId": "missing"})).status_code == 404
    assert search.questions == []


async def test_workspaces_list_the_single_implicit_library(api):
    body = (await api.get("/api/v1/workspaces")).json()
    assert len(body) == 1 and body[0]["name"]


@pytest.mark.parametrize("version", ["v2", "v3", "v4", "v5"])
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "chat"),
        ("GET", "documents"),
        ("GET", "workspaces"),
        ("GET", "conversations"),
        ("GET", "retrieval/configurations"),
    ],
)
async def test_later_api_versions_are_not_implemented_yet(api, version, method, path):
    response = await api.request(method, f"/api/{version}/{path}")
    assert response.status_code == 501
    body = response.json()
    assert (body["error"], body["message"]) == ("NOT_IMPLEMENTED", "Not implemented yet")
    assert body["path"] == f"/api/{version}/{path}"

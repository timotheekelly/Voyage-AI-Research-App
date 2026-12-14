import pytest

from app.repositories.evaluations import EvaluationRepository
from tests.conftest import wait_until

pytestmark = pytest.mark.integration


async def completed(app, evaluation_id):
    from bson import ObjectId

    async def check():
        doc = await EvaluationRepository(app.state.db).find(ObjectId(evaluation_id))
        return doc and doc["status"] in {"COMPLETED", "FAILED"}

    await wait_until(check)


async def test_runs_in_the_background_and_stores_recall_mrr_and_latency(app, api, fixtures, search):
    ws = await api.create_workspace("Eval")
    doc = await fixtures.save_document(ws)
    search.passages = fixtures.passages_for(doc)  # chunk 0 then chunk 1
    request = {
        "name": "baseline",
        "workspaceId": ws,
        "retrievalStrategy": "hybrid",
        "reranking": {"enabled": True, "candidateCount": 30, "finalResultCount": 5},
        "cases": [
            {"question": "q1", "expectedChunkIds": [str(search.passages[1].chunk_id)]},
            {"question": "q2", "expectedDocumentIds": [str(doc.id)]},
            {"question": "q3", "expectedDocumentIds": ["000000000000000000000abc"]},
        ],
    }
    created = await api.post("/api/v5/evaluations", json=request)
    assert created.status_code == 202 and created.json()["status"] == "PENDING"
    evaluation_id = created.json()["id"]
    await completed(app, evaluation_id)

    body = (await api.get(f"/api/v5/evaluations/{evaluation_id}")).json()
    assert body["status"] == "COMPLETED", body.get("failureReason")
    assert len(body["results"]) == 3
    assert [r["recallAtK"] for r in body["results"]] == [1.0, 1.0, 0.0]
    assert [r["reciprocalRank"] for r in body["results"]] == [0.5, 1.0, 0.0]  # relevant chunk is rank 2 in case 1
    agg = body["aggregate"]
    assert (agg["evaluatedCases"], agg["failedCases"]) == (3, 0)
    assert agg["meanRecallAtK"] == pytest.approx(2 / 3) and agg["mrr"] == pytest.approx(0.5)
    assert agg["averageLatencyMs"] >= 0 and agg["p95LatencyMs"] >= 0
    assert body["configuration"] == {
        "strategy": "hybrid",
        "embeddingConfiguration": "default",
        "k": 5,
        "reranking": {"enabled": True, "candidateCount": 30, "finalResultCount": 5},
    }
    assert len((await api.get("/api/v5/evaluations")).json()) == 1
    assert (
        await api.get(f"/api/v5/evaluations/{evaluation_id}", headers={"X-Test-User": "someone-else"})
    ).status_code == 403


async def test_failed_cases_are_reported_separately_and_not_scored_as_zero(app, api, fixtures, search):
    ws = await api.create_workspace("Eval")
    doc = await fixtures.save_document(ws)
    search.passages = fixtures.passages_for(doc)
    original = search.search

    async def flaky(q):
        if q.question == "boom":
            raise RuntimeError("retrieval exploded")
        return await original(q)

    search.search = flaky
    try:
        created = await api.post(
            "/api/v5/evaluations",
            json={
                "name": "partial",
                "workspaceId": ws,
                "cases": [
                    {"question": "ok", "expectedDocumentIds": [str(doc.id)]},
                    {"question": "boom", "expectedDocumentIds": [str(doc.id)]},
                ],
            },
        )
        await completed(app, created.json()["id"])
    finally:
        del search.search
    body = (await api.get(f"/api/v5/evaluations/{created.json()['id']}")).json()
    assert (body["aggregate"]["evaluatedCases"], body["aggregate"]["failedCases"], body["aggregate"]["meanRecallAtK"]) == (
        1,
        1,
        1.0,
    )
    assert body["results"][1]["error"] == "Retrieval failed." and "recallAtK" not in body["results"][1]


async def test_validates_datasets_and_authorization(make_api):
    owner = make_api()
    ws = await owner.create_workspace("Eval")
    post = lambda who, **body: who.post("/api/v5/evaluations", json={"name": "n", "workspaceId": ws, **body})  # noqa: E731
    assert (await post(owner, cases=[{"question": "q"}])).status_code == 400  # no relevance labels
    assert (await post(owner, cases=[])).status_code == 400
    valid = [{"question": "q", "expectedDocumentIds": ["d"]}]
    assert (await post(make_api(), cases=valid)).status_code == 403
    assert (await post(owner, cases=valid, embeddingConfiguration="nope")).status_code == 400
    assert (await owner.get("/api/v5/evaluations/000000000000000000000000")).status_code == 404

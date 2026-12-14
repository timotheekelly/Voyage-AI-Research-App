import pytest

pytestmark = pytest.mark.integration
VERSIONS = ["v1", "v2", "v3", "v4", "v5"]


@pytest.mark.parametrize("version", VERSIONS)
async def test_every_version_serves_the_shared_endpoints_independently(api, version):
    assert (await api.get(f"/api/{version}/workspaces")).status_code == 200
    no_workspace = await api.get(f"/api/{version}/documents")  # no workspace yet: explicit, not a silent empty list
    assert no_workspace.status_code == 400
    assert no_workspace.json()["message"] == "You do not belong to any workspace yet. Create one first."
    assert (await api.get(f"/api/{version}/conversations")).status_code == 200


@pytest.mark.parametrize("version", VERSIONS)
async def test_every_version_has_its_own_chat_endpoint(api, version):
    # Reaches validation of that version's own request type (blank question) rather than a 404.
    response = await api.post(f"/api/{version}/chat", json={"question": "  ", "workspaceId": "w"})
    assert response.status_code == 400 and response.json()["error"] == "VALIDATION_FAILED"


async def test_unknown_version_is_not_found(api):
    assert (await api.get("/api/v6/workspaces")).status_code == 404


async def test_version_specific_endpoints_exist_only_in_their_versions(api):
    assert (await api.get("/api/v3/retrieval/options")).status_code == 404
    assert (await api.get("/api/v5/evaluations")).status_code == 200
    assert (await api.get("/api/v4/evaluations")).status_code == 404
    assert (await api.get("/api/v4/retrieval/configurations")).status_code == 404


async def test_creates_workspace_and_enforces_membership(make_api):
    owner, other = make_api(), make_api()
    response = await owner.post("/api/v4/workspaces", json={"name": "Nuclear", "description": "Energy research"})
    assert response.status_code == 201
    body = response.json()
    assert response.headers["location"] == f"/api/v4/workspaces/{body['id']}"
    assert body["ownerId"] == owner.user and body["memberIds"] == [owner.user]

    assert (await owner.get(f"/api/v1/workspaces/{body['id']}")).status_code == 200
    forbidden = await other.get(f"/api/v1/workspaces/{body['id']}")
    assert forbidden.status_code == 403 and forbidden.json()["error"] == "FORBIDDEN"
    assert (await other.get(f"/api/v2/workspaces/{body['id']}/documents")).status_code == 403
    assert (await other.get("/api/v1/workspaces")).json() == []
    assert (await owner.get("/api/v1/workspaces/000000000000000000000000")).status_code == 404
    assert (await owner.get("/api/v1/workspaces/not-an-object-id")).status_code == 404


async def test_duplicate_workspace_name_for_the_same_owner_conflicts(api):
    await api.create_workspace("Same")
    response = await api.post("/api/v1/workspaces", json={"name": "same"})
    assert response.status_code == 409 and response.json()["status"] == 409


async def test_error_responses_are_structured(api):
    missing = await api.get("/api/v1/documents/000000000000000000000000")
    body = missing.json()
    assert missing.status_code == 404
    assert (body["status"], body["error"], body["message"], body["path"]) == (
        404,
        "NOT_FOUND",
        "Document was not found.",
        "/api/v1/documents/000000000000000000000000",
    )
    assert body["timestamp"]
    malformed = await api.post("/api/v1/workspaces", content="{bad json", headers={"Content-Type": "application/json"})
    assert malformed.status_code == 400 and malformed.json()["error"] == "MALFORMED_REQUEST"
    invalid = await api.post("/api/v1/workspaces", json={"name": ""})
    assert invalid.status_code == 400 and invalid.json()["details"]


async def test_cors_allows_only_configured_origins(api):
    allowed = await api.request(
        "OPTIONS", "/api/v1/workspaces", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"}
    )
    assert allowed.status_code == 200 and allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    denied = await api.request(
        "OPTIONS", "/api/v1/workspaces", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"}
    )
    assert "access-control-allow-origin" not in denied.headers


async def test_health_is_public(api):
    assert (await api.get("/health")).json() == {"status": "UP"}

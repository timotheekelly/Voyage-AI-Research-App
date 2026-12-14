import pytest

from app.main import create_app
from tests.conftest import make_settings

pytestmark = pytest.mark.integration


async def test_unauthenticated_requests_get_a_structured_401_in_jwt_mode(mongo_uri, tmp_path):
    app = create_app(make_settings(mongo_uri, tmp_path, auth_mode="jwt", jwt_issuer_uri="https://issuer.example"))
    async with app.router.lifespan_context(app):
        import httpx

        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        for headers in ({}, {"Authorization": "Bearer not-a-real-token"}, {"Authorization": "Basic abc"}):
            response = await client.get("/api/v1/workspaces", headers=headers)
            body = response.json()
            assert response.status_code == 401 and body["error"] == "UNAUTHORIZED" and body["path"] == "/api/v1/workspaces"
        assert (await client.get("/health")).status_code == 200
        await client.aclose()
        await app.state.db.client.drop_database(app.state.db.name)


def test_jwt_mode_without_an_issuer_fails_fast_and_dev_mode_is_refused_in_production(mongo_uri, tmp_path):
    from app.security import JwtVerifier

    with pytest.raises(RuntimeError, match="JWT_ISSUER_URI"):
        JwtVerifier(make_settings(mongo_uri, tmp_path, auth_mode="jwt"))
    with pytest.raises(ValueError, match="production"):
        make_settings(mongo_uri, tmp_path, auth_mode="dev", app_env="production")

"""Authentication. Identity always comes from a trusted source, never from a client-supplied user id.

* jwt (default): validates an OIDC bearer token (signature via the issuer's JWKS, issuer, optional audience).
  The user id is the token's `sub` claim.
* dev: every request is authenticated as one seeded user. Local development only; refused when APP_ENV=production.
"""

import asyncio
import logging

import httpx
import jwt
from fastapi import Request

from app.config import Settings
from app.errors import ApiException

log = logging.getLogger(__name__)


class JwtVerifier:
    def __init__(self, settings: Settings):
        if not (settings.jwt_issuer_uri or settings.jwt_jwks_uri):
            raise RuntimeError(
                "AUTH_MODE=jwt requires JWT_ISSUER_URI (or JWT_JWKS_URI). For local development set AUTH_MODE=dev "
                "(it authenticates every request as a seeded test user)."
            )
        self._s = settings
        self._jwks: jwt.PyJWKClient | None = None
        self._lock = asyncio.Lock()

    async def _client(self) -> jwt.PyJWKClient:
        async with self._lock:
            if self._jwks is None:
                uri = self._s.jwt_jwks_uri
                if not uri:  # OIDC discovery
                    discovery = self._s.jwt_issuer_uri.rstrip("/") + "/.well-known/openid-configuration"
                    async with httpx.AsyncClient(timeout=10) as http:
                        uri = (await http.get(discovery)).raise_for_status().json()["jwks_uri"]
                self._jwks = jwt.PyJWKClient(uri)
            return self._jwks

    async def verify(self, token: str) -> str:
        try:
            jwt.get_unverified_header(token)  # not even a JWT: reject before contacting the identity provider
            client = await self._client()
            key = await asyncio.to_thread(client.get_signing_key_from_jwt, token)  # may fetch the JWKS over HTTP
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["RS256", "RS384", "RS512", "ES256", "ES384", "PS256"],
                issuer=self._s.jwt_issuer_uri or None,
                audience=self._s.jwt_audience or None,
                options={"verify_aud": bool(self._s.jwt_audience), "verify_iss": bool(self._s.jwt_issuer_uri)},
            )
            return str(claims["sub"])
        except (jwt.PyJWTError, KeyError) as exc:
            raise ApiException(401, "UNAUTHORIZED", "Authentication is required.") from exc
        except httpx.HTTPError as exc:
            log.error("Could not reach the identity provider", exc_info=exc)
            raise ApiException.unavailable("AUTH_UNAVAILABLE", "The identity provider is unavailable.", exc) from exc


async def authenticate(request: Request) -> str:
    """Returns the authenticated user id or raises 401."""
    settings: Settings = request.app.state.settings
    if settings.auth_mode == "dev":
        return settings.dev_user_id
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise ApiException(401, "UNAUTHORIZED", "Authentication is required.")
    return await request.app.state.jwt_verifier.verify(token)

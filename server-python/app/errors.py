"""Structured error responses: every failure looks like {timestamp, status, error, message, path[, details]}."""

import logging
from datetime import UTC, datetime

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pymongo.errors import ConnectionFailure, PyMongoError, ServerSelectionTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)


class ApiException(Exception):
    """An expected failure with an HTTP status and a stable error code. Messages are safe to show to clients."""

    def __init__(self, status_code: int, code: str, message: str, *, cause: BaseException | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.__cause__ = cause

    @classmethod
    def bad_request(cls, message: str) -> "ApiException":
        return cls(400, "BAD_REQUEST", message)

    @classmethod
    def not_found(cls, what: str) -> "ApiException":
        return cls(404, "NOT_FOUND", f"{what} was not found.")

    @classmethod
    def forbidden(cls, message: str) -> "ApiException":
        return cls(403, "FORBIDDEN", message)

    @classmethod
    def conflict(cls, message: str) -> "ApiException":
        return cls(409, "CONFLICT", message)

    @classmethod
    def unavailable(cls, code: str, message: str, cause: BaseException | None = None) -> "ApiException":
        """An external dependency (Atlas, the LLM provider) is unavailable or misconfigured."""
        return cls(503, code, message, cause=cause)


def _body(status: int, code: str, message: str, path: str, details: list[str] | None = None) -> JSONResponse:
    body: dict[str, object] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "status": status,
        "error": code,
        "message": message,
        "path": path,
    }
    if details:
        body["details"] = details
    return JSONResponse(status_code=status, content=body)


_HTTP_CODES = {
    401: ("UNAUTHORIZED", "Authentication is required."),
    403: ("FORBIDDEN", "You do not have access to this resource."),
    404: ("NOT_FOUND", "No such endpoint."),
    405: ("METHOD_NOT_ALLOWED", "This HTTP method is not supported for this endpoint."),
    413: ("PAYLOAD_TOO_LARGE", "The uploaded file exceeds the maximum allowed size."),
    415: ("UNSUPPORTED_MEDIA_TYPE", "The request content type is not supported."),
}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiException)
    async def api_exception(request: Request, exc: ApiException) -> JSONResponse:
        if exc.status_code >= 500:
            log.error("%s %s: %s", request.method, request.url.path, exc.message, exc_info=exc)
        return _body(exc.status_code, exc.code, exc.message, request.url.path)

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        # Unknown fields and unparseable JSON mean the client sent something this API version does not support,
        # so older versions never silently ignore settings they do not understand.
        if any(e["type"] in {"extra_forbidden", "json_invalid"} for e in errors):
            return _body(
                400,
                "MALFORMED_REQUEST",
                "The request body is malformed or contains fields that this API version does not support.",
                request.url.path,
            )
        details = [f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['msg']}" for e in errors]
        return _body(400, "VALIDATION_FAILED", "The request is invalid.", request.url.path, details)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code, message = _HTTP_CODES.get(exc.status_code, ("ERROR", "The request could not be processed."))
        return _body(exc.status_code, code, message, request.url.path)

    @app.exception_handler(ServerSelectionTimeoutError)
    @app.exception_handler(ConnectionFailure)
    async def database_down(request: Request, exc: PyMongoError) -> JSONResponse:
        log.error("MongoDB unavailable", exc_info=exc)
        return _body(503, "SERVICE_UNAVAILABLE", "The database is temporarily unavailable.", request.url.path)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
        return _body(500, "INTERNAL_ERROR", "An unexpected error occurred.", request.url.path)

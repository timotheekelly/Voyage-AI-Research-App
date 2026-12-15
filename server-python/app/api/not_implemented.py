from fastapi import APIRouter

from app.errors import ApiException

# API versions 2-5 are reserved for later parts of the tutorial series. Every route under them answers 501.
router = APIRouter(include_in_schema=False)


@router.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def not_implemented(path: str):
    raise ApiException.not_implemented()

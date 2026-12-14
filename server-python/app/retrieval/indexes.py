import asyncio
import time

from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.database import CHUNKS
from app.errors import ApiException


class AtlasIndexService:
    """Checks, via $listSearchIndexes, that a required Atlas index exists and is queryable.

    Without this, a missing index can silently return no results. The index list is cached briefly.
    """

    def __init__(self, db: AsyncDatabase, ttl_seconds: float):
        self._col = db[CHUNKS]
        self._ttl = ttl_seconds
        self._cached: list[dict] = []
        self._cached_at = float("-inf")
        self._lock = asyncio.Lock()

    async def require_queryable(self, index_name: str) -> None:
        """Raises 503 if Atlas Search is unavailable, or the index is missing or still building."""
        index = await self._find(index_name, force=False) or await self._find(index_name, force=True)
        if index is None:
            raise ApiException.unavailable(
                "MISSING_INDEX",
                f"The Atlas index '{index_name}' does not exist. Create it from the definitions in the atlas/ "
                "directory (see README).",
            )
        if not index.get("queryable"):
            raise ApiException.unavailable(
                "INDEX_NOT_READY",
                f"The Atlas index '{index_name}' exists but is not queryable yet (status: {index.get('status')}).",
            )

    async def unavailable_reason(self, index_name: str) -> str | None:
        """Non-throwing variant for the configurations endpoint: None if queryable, else a reason."""
        try:
            await self.require_queryable(index_name)
        except ApiException as exc:
            return exc.message
        return None

    async def _find(self, name: str, *, force: bool) -> dict | None:
        return next((d for d in await self._list(force) if d.get("name") == name), None)

    async def _list(self, force: bool) -> list[dict]:
        async with self._lock:
            if not force and time.monotonic() < self._cached_at + self._ttl:
                return self._cached
            try:
                cursor = await self._col.aggregate([{"$listSearchIndexes": {}}])
                self._cached = await cursor.to_list()
            except PyMongoError as exc:
                raise ApiException.unavailable(
                    "ATLAS_SEARCH_UNAVAILABLE",
                    "Atlas Search / Vector Search is not available on this deployment. A MongoDB Atlas cluster is required.",
                    exc,
                ) from exc
            self._cached_at = time.monotonic()
            return self._cached

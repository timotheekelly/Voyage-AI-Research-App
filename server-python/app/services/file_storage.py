import asyncio
from pathlib import Path


class FileStorage:
    """Stores original uploads on the local filesystem; binaries stay out of MongoDB.

    This small concrete class is the only thing to replace to move to GridFS or object storage. Keys are
    server-generated, never client-supplied.
    """

    def __init__(self, root: Path):
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        path = (self._root / key).resolve()
        if not path.is_relative_to(self._root):
            raise ValueError("Invalid storage key")
        return path

    async def store(self, key: str, data: bytes) -> None:
        def write() -> None:
            self._root.mkdir(parents=True, exist_ok=True)
            self._path(key).write_bytes(data)

        await asyncio.to_thread(write)

    async def load(self, key: str) -> bytes:
        return await asyncio.to_thread(self._path(key).read_bytes)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._path(key).unlink, True)

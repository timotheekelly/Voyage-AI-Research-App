"""Create the two Atlas indexes the application needs on document_chunks.

    uv run python scripts/create_indexes.py          # reads MONGODB_URI / MONGODB_DATABASE from .env

This WRITES to your cluster (it creates a collection if needed and two search indexes). Read atlas/*.json first.
Index builds take a few minutes; the application checks that they are queryable before using them.
"""

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# `python scripts/x.py` puts scripts/ (not the project root) on sys.path, so make `app` importable.
sys.path.insert(0, str(PROJECT_ROOT))

from urllib.parse import urlsplit  # noqa: E402

from pymongo import MongoClient  # noqa: E402
from pymongo.errors import OperationFailure  # noqa: E402
from pymongo.operations import SearchIndexModel  # noqa: E402

from app.config import Settings  # noqa: E402
from app.database import CHUNKS, tls_options  # noqa: E402

ATLAS_DIR = PROJECT_ROOT / "atlas"


def main() -> None:
    # Read .env from the project root regardless of the directory the script is run from.
    settings = Settings(_env_file=PROJECT_ROOT / ".env")  # type: ignore[call-arg]
    uri = urlsplit(settings.mongodb_uri)
    print(f"Connecting as '{uri.username}' to {uri.hostname}, database '{settings.mongodb_database}' ...")
    client: MongoClient = MongoClient(settings.mongodb_uri, **tls_options(settings.mongodb_uri))
    db = client[settings.mongodb_database]
    try:
        db.command("ping")
        collections = db.list_collection_names()
    except OperationFailure as exc:
        if exc.code == 8000:  # AtlasError: bad auth
            raise SystemExit(
                "Authentication failed. Check the user and password in MONGODB_URI. Special characters in the password "
                "(@ : / ? # %) must be percent-encoded, and a MONGODB_URI exported in your shell overrides .env."
            ) from exc
        raise
    if CHUNKS not in collections:
        db.create_collection(CHUNKS)  # search indexes need the collection to exist
    existing = {i["name"] for i in db[CHUNKS].list_search_indexes()}
    for file in ("chunk_vector_index.json", "chunk_text_index.json"):
        spec = json.loads((ATLAS_DIR / file).read_text())
        if spec["name"] in existing:
            print(f"Index '{spec['name']}' already exists, skipping")
            continue
        print(f"Creating {spec['type']} index '{spec['name']}' on {settings.mongodb_database}.{CHUNKS} ...")
        db[CHUNKS].create_search_index(SearchIndexModel(definition=spec["definition"], name=spec["name"], type=spec["type"]))
    print("Done. Both indexes must report queryable=true before searches work:")
    print("  db.document_chunks.aggregate([{ $listSearchIndexes: {} }])")
    client.close()


if __name__ == "__main__":
    main()

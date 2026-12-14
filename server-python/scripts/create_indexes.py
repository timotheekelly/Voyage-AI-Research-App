"""Create the two Atlas indexes the application needs on document_chunks.

    uv run python scripts/create_indexes.py          # reads MONGODB_URI / MONGODB_DATABASE from .env

This WRITES to your cluster (it creates a collection if needed and two search indexes). Read atlas/*.json first.
Index builds take a few minutes; the application checks that they are queryable before using them.
"""

import json
from pathlib import Path

from pymongo import MongoClient
from pymongo.operations import SearchIndexModel

from app.config import get_settings
from app.database import CHUNKS

ATLAS_DIR = Path(__file__).resolve().parent.parent / "atlas"


def main() -> None:
    settings = get_settings()
    client: MongoClient = MongoClient(settings.mongodb_uri)
    db = client[settings.mongodb_database]
    if CHUNKS not in db.list_collection_names():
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

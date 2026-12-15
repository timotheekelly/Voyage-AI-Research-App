# Voyage Research

A research assistant that shows how the retrieval layer for AI applications is built on **MongoDB Atlas** and
**Voyage AI**. This branch is **Part 1**: document ingestion, Atlas automated embeddings, vector search and answers with
source citations. Later parts add hybrid search, native reranking, multi-tenant filtering and optimization.

| Directory | What it is |
|---|---|
| [`client/`](client/README.md) | React 19 + TypeScript + Vite + Tailwind v4 frontend. Runs without a backend, with an optional labelled demo mode. |
| [`server-python/`](server-python/README.md) | FastAPI backend: ingestion, `/api/v1`, Atlas Vector Search. `/api/v2` to `/api/v5` return `501 Not implemented yet`. |

**New here?** Follow the step-by-step [Part 1 tutorial](docs/part-1-tutorial.md) to build the backend from scratch.

## Run it

```bash
# 1. Backend (needs an Atlas cluster and an OpenAI key; see server-python/README.md)
cd server-python
cp .env.example .env                                    # set MONGODB_URI and OPENAI_API_KEY
uv sync
uv run python scripts/create_indexes.py                 # creates the Atlas vector index (writes to your cluster)
uv run uvicorn app.main:get_app --factory --port 8080   # http://localhost:8080

# 2. Frontend
cd ../client
npm install
npm run dev                                             # http://localhost:5173
```

In the app's Settings page API V1 is the only selectable version; V2 to V5 are greyed out. To explore the UI without a
backend, run `VITE_USE_MOCK_API=true npm run dev` in `client/`.

## Tests

```bash
cd client && npm test               # Vitest, no backend
cd server-python && uv run pytest   # needs Docker (Testcontainers MongoDB)
```

## Status

Both test suites pass. **The Atlas-specific paths (automated embedding, `$vectorSearch` against a real index, generated
answers) are not covered by automated tests**; they follow the current MongoDB documentation and the pipeline shape is
unit-tested. See `server-python/README.md` for details and limitations.

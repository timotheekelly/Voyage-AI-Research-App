# Research Intelligence: Python backend (Part 1)

A FastAPI backend for a research assistant built on **MongoDB Atlas** and **Voyage AI**. Part 1 covers document
ingestion, **Atlas automated embedding**, **Atlas Vector Search** and answers with source citations. The React app in
[`../client`](../client/README.md) works against it.

API versions 2 to 5 (hybrid search, reranking, multi-tenancy, optimization) belong to later parts of the series. Every
route under `/api/v2` … `/api/v5` returns `501 {"error": "NOT_IMPLEMENTED", "message": "Not implemented yet"}`.

## How it works

```
Upload → validate → extract (PyMuPDF) → normalize → chunk → store chunks in MongoDB
                                                             └─ Atlas automated embedding (asynchronous, inside the index)
Question → $vectorSearch (query = the question text) → top chunks → LLM → verified citations
```

**Automated embedding.** The vector index declares `content` as an `autoEmbed` field with a Voyage model
(`atlas/chunk_vector_index.json`). Atlas generates a vector for every chunk when it is inserted and keeps it in sync, so
there is no embedding pipeline in this application to build, rate-limit, retry or keep consistent with the data, and **the
app never calls the Voyage embedding API**. Queries work the same way: `$vectorSearch` takes the question as text and Atlas
embeds it with the index's model, so there is no query-embedding code either. Embedding is asynchronous, so a stored chunk is
not immediately searchable (see "Readiness").

**Layers.** `api/` (thin routers) → `services/` (business logic) → `repositories/` (explicit MongoDB queries) / `retrieval/`
(the Atlas pipeline) / `generation/` (prompt, LLM, citations) / `ingestion/` (extract, chunk). `schemas/` are the Pydantic
request/response DTOs; `models/` are the internal MongoDB document representations. No ODM, no orchestration framework.

**One library.** Part 1 has a single implicit research library and no authentication. Documents and chunks still carry a
`workspace_id` so workspaces and per-user access can be added later without a data migration.

## Prerequisites

* Python 3.12+ and [uv](https://docs.astral.sh/uv/)
* A MongoDB Atlas cluster. Automated embedding is generally available on Atlas and works on all tiers, including M0
  ([docs](https://www.mongodb.com/docs/vector-search/crud-embeddings/automated-embedding/))
* An OpenAI API key (answer generation)
* Docker, only for the integration tests

## Atlas setup

On Atlas, MongoDB hosts the Voyage models, so **no Voyage API key is needed**. Embedding usage is billed per token
(queries included), and an M0 cluster without a payment method is limited to 3 embedding requests per minute. That limit
applies to searches and to the readiness probe, so on such a cluster set `READINESS_POLL_INTERVAL_SECONDS=60` or more.

1. Copy `.env.example` to `.env` and set `MONGODB_URI` and `OPENAI_API_KEY`.
2. Create the vector index on `document_chunks`. This **writes to your cluster**; read `atlas/chunk_vector_index.json` first.
   ```bash
   uv run python scripts/create_indexes.py
   ```
   or create it in the Atlas UI (*Search & Vector Search → Create*, JSON editor) from that file.
3. Wait until the index shows `queryable: true`.

The index embeds `content` with `voyage-4` (`voyage-4-lite` and `voyage-4-large` also work) and declares `ready` and
`document_id` as `filter` fields so they can pre-filter inside `$vectorSearch`.

A missing or still-building index returns `503 MISSING_INDEX` / `INDEX_NOT_READY` (checked with `$listSearchIndexes`), and a
non-Atlas deployment returns `503 ATLAS_SEARCH_UNAVAILABLE`. Nothing silently falls back to another search.

> **Doc discrepancy.** The automated-embedding overview shows the query as a plain string (`"query": "<text>"`), while the
> `$vectorSearch` reference defines `query` as `{"text": "<text>"}`. This code sends the plain string, which worked against an
> Atlas cluster in testing. If your deployment rejects it, set `ATLAS_VECTOR_QUERY_AS_OBJECT=true`.

## Environment variables

Loaded with Pydantic Settings from the environment or `.env`. A variable exported in your shell **overrides** `.env`.

| Variable | Default | Purpose |
|---|---|---|
| `MONGODB_URI` | *(required)* | Atlas connection string |
| `MONGODB_DATABASE` | `research_intelligence_py` | Database for this backend |
| `ATLAS_VECTOR_SEARCH_INDEX` | `chunk_vector_index` | Vector index name |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | `""`, `gpt-4o-mini` | LLM for answers. Without a key, chat returns `503 LLM_NOT_CONFIGURED` |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173` | Comma-separated; never `*` in production |
| `CHUNK_SIZE`, `CHUNK_OVERLAP` | `500`, `75` | Tokens per chunk and overlap |
| `RETRIEVAL_LIMIT`, `VECTOR_NUM_CANDIDATES` | `5`, `100` | Passages given to the LLM; neighbours Atlas considers |
| `FILE_STORAGE_DIR`, `MAX_UPLOAD_BYTES` | `./data/uploads`, 25 MB | Original files stay out of MongoDB |
| `READINESS_POLL_INTERVAL_SECONDS`, `READINESS_TIMEOUT_SECONDS` | `20`, `900` | See "Readiness" |
| `LOG_FORMAT` | `plain` | `json` for one JSON object per log line |

## Run it

```bash
cd server-python
uv sync
uv run python scripts/create_indexes.py                 # once (see above)
uv run uvicorn app.main:get_app --factory --port 8080   # http://localhost:8080  (OpenAPI docs: /docs)
```

For the frontend: `cd ../client && npm install && npm run dev`. Try `test.http` or the interactive docs at `/docs`.

## API (`/api/v1`)

| Method | Path | |
|---|---|---|
| `GET` | `/workspaces` | The single implicit library |
| `GET`, `POST` | `/documents` | Multipart upload: `file`, optional `title`, `author`, `publicationYear`, `source`, `tags` |
| `GET`, `DELETE` | `/documents/{id}` | `409` while the document is processing |
| `POST` | `/chat` | `{ "question", "conversationId"? }` |
| `GET`, `POST` | `/conversations` | |
| `GET`, `DELETE` | `/conversations/{id}` | Includes the messages |

```bash
curl -s localhost:8080/api/v1/chat -H 'Content-Type: application/json' \
  -d '{ "question": "What are the main findings about nuclear energy?" }'
```

```jsonc
{
  "conversationId": "…",
  "answer": "The documents identify several findings [1].",
  "citations": [{ "reference": 1, "documentId": "…", "chunkId": "…", "title": "Nuclear Energy Review", "pageNumber": 12,
                  "sectionTitle": null, "passage": "…full chunk…", "excerpt": "…first 300 characters…", "score": 0.83 }]
}
```

Unknown request fields are rejected with `400 MALFORMED_REQUEST`. Errors always look like
`{timestamp, status, error, message, path[, details]}`: 400, 404, 409, 413, 501 for later API versions, 503 for
Atlas, index, embedding or LLM problems, and a generic 500 whose details are only logged.

## Behaviour worth knowing

* **Readiness.** The docs describe no per-document "embedded" status. `ReadinessMonitor` runs an *exact* `$vectorSearch`
  filtered to one document and marks it `READY` only when it returns **all** of that document's chunks; only then are the
  chunks flagged `ready: true`, which every search requires. A document not queryable within `READINESS_TIMEOUT_SECONDS`
  becomes `FAILED` with a reason and its chunks are removed, so it never looks ready early or stays `PROCESSING` forever.
  Each probe embeds one short string (rate-limited and billed like a query), so keep the interval modest on rate-limited clusters.
* **Citations.** Retrieved passages are numbered `[1]..[N]` in the prompt and the model is told to treat them as untrusted
  data. In application code every `[n]` the model writes is checked against those passages: invented markers are removed,
  valid ones are renumbered by first use, and `citations` lists exactly the cited chunks. The model never supplies ids,
  titles or pages. Plain-text documents have no page number, and none is invented. If nothing is retrieved, a fixed notice
  is returned without calling the model; if retrieval or the model fails you get a 503, never an invented answer.
* **Async and CPU work.** Mongo and LLM calls are async. PDF parsing and tokenizing run in worker threads
  (`asyncio.to_thread`). Ingestion uses a small bounded in-process queue (no Celery or Redis); a full queue returns 503.
* **Chunking** is sized in tokens with `tiktoken` `cl100k_base`, an approximation of Voyage's tokenizer. Chunks never cross
  a PDF page or Markdown section and carry exact character offsets.

## Tests

```bash
uv run pytest                 # unit + MongoDB integration (needs Docker)
uv run pytest tests/unit      # no Docker
uv run ruff check . && uv run ruff format --check .
```

* **Unit:** chunking, extraction (PDF, Markdown, text), citation resolution and prompt construction, and the shape of the
  `$vectorSearch` pipeline.
* **Integration (`-m integration`):** the real FastAPI app against a **real MongoDB** (Testcontainers `mongo:8.0`): upload and
  ingestion, readiness, chat, conversations, error shapes and the `501` responses for later versions. Only two things are
  replaced with controlled doubles: the Atlas-only vector search and the paid LLM call.

## Known limitations

* **The Atlas-specific paths are not covered by automated tests**: automated embedding, `$vectorSearch` against a real
  index, and generated answers need a live Atlas cluster and an OpenAI key. The pipeline shape is unit-tested.
* To change the embedding model you create a new index and drop the old one; there is no in-place model switch.
* Conversation history is stored but not fed back into the prompt; each question is answered from fresh retrieval.
* Scanned PDFs (no text layer) fail extraction; there is no OCR. List endpoints are not paginated.

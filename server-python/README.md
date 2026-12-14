# Research Intelligence: Python backend

A FastAPI backend for a research assistant built on **MongoDB Atlas** and **Voyage AI**. It has the same five API
versions and the same JSON contract as the Java backend in [`../server`](../server/README.md), so the React app in
[`../client`](../client/README.md) works against either one. Application data, semantic search, full-text search, hybrid
fusion, reranking, metadata filtering and conversational state all live in one MongoDB database.

| Version | Retrieval | Adds |
|---|---|---|
| V1 | `$vectorSearch` | Atlas automated embedding, semantic retrieval, cited answers |
| V2 | + `$search`, `$rankFusion` | `vector` / `text` / `hybrid` strategies |
| V3 | + `$rerank` | Native Voyage reranking, candidate/final counts |
| V4 | + metadata filters | Workspace scoping across tenants, year / type / tags filters |
| V5 | + configuration, diagnostics | Server-defined retrieval configurations, measured latencies, offline evaluation (Recall@K, MRR, p95) |

All five run at the same time (`/api/v1` … `/api/v5`).

## How the retrieval layer works

```
Upload → validate → extract (PyMuPDF) → normalize → chunk → store chunks in MongoDB
                                                             └─ Atlas automated embedding (asynchronous, inside the index)
Question → $vectorSearch (query = the question text) ─┐
         → $search (BM25)                              ├─ $rankFusion ─ $rerank ─ top chunks → LLM → verified citations
```

**Automated embedding.** The vector index declares `content` as an `autoEmbed` field with a Voyage model
(`atlas/chunk_vector_index.json`). Atlas generates a vector for every chunk when it is inserted or changed, and keeps it
in sync. There is no embedding pipeline in this application to build, rate-limit, retry, batch or keep consistent with the
data, and **the app never calls the Voyage embedding API**. Queries work the same way: `$vectorSearch` takes the question as
text and Atlas embeds it with the index's model at query time, so there is no query-embedding code either.
Documents are embedded asynchronously, so a stored chunk is not immediately searchable. See "Readiness" below.

**Layers.** `api/` (thin FastAPI routers) → `services/` (business logic) → `repositories/` (explicit MongoDB queries) /
`retrieval/` (Atlas pipelines) / `generation/` (prompt, LLM, citations) / `ingestion/` (extract, chunk). `schemas/` are the
Pydantic request/response DTOs; `models/` are the internal MongoDB document representations. There is no ODM and no
orchestration framework: every query and pipeline is visible code.

## Prerequisites

* Python 3.12+ and [uv](https://docs.astral.sh/uv/)
* A MongoDB Atlas cluster with Vector Search and Atlas Search. `$rankFusion` needs MongoDB 8.0+. `$rerank` needs a newer
  server (the docs say 9.0; the quickstart says 8.3 for non-`rerank-3` models), has to be enabled in *Project Settings →
  Native Reranking*, and is not available on self-managed or Atlas Local deployments.
* An OpenAI API key (answer generation)
* Docker, only for the integration tests

Automated embedding and `$rerank` are **Preview** features, so syntax and availability can change. This code follows the
current MongoDB documentation:
[automated embedding](https://www.mongodb.com/docs/vector-search/crud-embeddings/automated-embedding/),
[`$rerank`](https://www.mongodb.com/docs/vector-search/query/aggregation-stages/rerank/),
[`$rankFusion`](https://www.mongodb.com/docs/manual/reference/operator/aggregation/rankfusion/).

## MongoDB Atlas setup

On Atlas, MongoDB hosts the Voyage models: **no Voyage API key is needed** here or in the index definition.
Embedding usage is billed per token, and shared/free tiers have low embedding rate limits (for example 3 requests per
minute on M0 without a payment method), which affects queries and the readiness probe.

1. Copy `.env.example` to `.env` and set `MONGODB_URI` and `OPENAI_API_KEY`.
2. Create the two indexes on `document_chunks`. This **writes to your cluster**; read `atlas/*.json` first.
   ```bash
   uv run python scripts/create_indexes.py
   ```
   or create them by hand in the Atlas UI (*Search & Vector Search → Create*, JSON editor) using the files below.
3. Wait until both show `queryable: true`.

| File | Type | Purpose |
|---|---|---|
| `atlas/chunk_vector_index.json` | `vectorSearch` | `autoEmbed` on `content` (`voyage-4`; also `voyage-4-lite`, `voyage-4-large`) plus `filter` fields so access control and metadata filters run *inside* `$vectorSearch` |
| `atlas/chunk_text_index.json` | `search` | Lexical index on `content`; `token`/`number`/`objectId`/`boolean` mappings for the same filters |

Missing features fail loudly and are **never** silently replaced by another algorithm: a missing or still-building index
returns `503 MISSING_INDEX` / `INDEX_NOT_READY` (checked with `$listSearchIndexes`), an unsupported `$rankFusion` or `$rerank`
returns `503 ATLAS_FEATURE_UNAVAILABLE`, a non-Atlas deployment returns `503 ATLAS_SEARCH_UNAVAILABLE`.

> **Doc discrepancy.** The Atlas docs' code sample shows the automated-embedding query as a plain string
> (`"query": "<text>"`), while some prose says `query.text`. This code sends the plain string. If your deployment
> rejects it, set `ATLAS_VECTOR_QUERY_AS_OBJECT=true` (it sends `{"text": "<text>"}`).

## Environment variables

Loaded with Pydantic Settings from the environment or `.env`.

| Variable | Default | Purpose |
|---|---|---|
| `MONGODB_URI` | *(required)* | Atlas connection string |
| `MONGODB_DATABASE` | `research_intelligence_py` | Different from the Java backend's default so they never share collections |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | `""`, `gpt-4o-mini` | LLM for answers (OpenAI SDK). Without a key, chat returns `503 LLM_NOT_CONFIGURED` |
| `ATLAS_VECTOR_SEARCH_INDEX`, `ATLAS_SEARCH_INDEX` | `chunk_vector_index`, `chunk_text_index` | Index names |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173` | Comma-separated; never `*` in production |
| `AUTH_MODE` | `jwt` | `jwt` validates bearer tokens (needs `JWT_ISSUER_URI` or `JWT_JWKS_URI`); `dev` authenticates every request as `DEV_USER_ID` |
| `SEED_DEV_DATA` | `false` | With `AUTH_MODE=dev`, seeds two workspaces (one yours, one someone else's) |
| `APP_ENV` | `development` | `production` refuses to start with `AUTH_MODE=dev` |
| `CHUNK_SIZE`, `CHUNK_OVERLAP` | `500`, `75` | Tokens per chunk and overlap |
| `FILE_STORAGE_DIR`, `MAX_UPLOAD_BYTES` | `./data/uploads`, 25 MB | Original files stay out of MongoDB |
| `READINESS_POLL_INTERVAL_SECONDS`, `READINESS_TIMEOUT_SECONDS` | `20`, `900` | See "Readiness" |
| `DEFAULT_CANDIDATE_COUNT`, `DEFAULT_FINAL_RESULT_COUNT` | `30`, `5` | Retrieval defaults |
| `RERANK_MODEL` | `rerank-2.5` | Voyage reranker used by `$rerank` |
| `EXTRA_RETRIEVAL_CONFIGURATIONS` | *(empty)* | JSON list of extra V5 configurations, each needing its own Atlas index |
| `LOG_FORMAT` | `plain` | `json` for one JSON object per log line |

## Run it

```bash
cd server-python
uv sync
uv run python scripts/create_indexes.py                 # once (see above)
uv run uvicorn app.main:get_app --factory --port 8080   # http://localhost:8080  (OpenAPI docs: /docs)
```

Port 8080 matches the client's default `VITE_API_BASE_URL`; stop the Java backend first if it is running. For the
frontend: `cd ../client && npm install && npm run dev`. `AUTH_MODE=dev` and `SEED_DEV_DATA=true` (the `.env.example`
defaults) make the UI work with no login; the dev user owns workspace `6a0000000000000000000001`.

Try `test.http` (all five versions) or the interactive docs at `/docs`.

## Behaviour worth knowing

* **Authorization in every version.** The caller must be a workspace member (404 if it does not exist, 403 if not a
  member). The authorized workspace ids are placed **inside** each Atlas stage's filter (`$vectorSearch.filter`, `$search`
  `compound.filter`, and both `$rankFusion` input pipelines), so other tenants' chunks are never retrieved. V4/V5 may omit
  `workspaceId` to search all of the caller's workspaces. Conversations are private to their creator.
* **Strict versions.** Request models forbid unknown fields, so V1 rejects `retrievalStrategy` with `400 MALFORMED_REQUEST`
  rather than silently ignoring it.
* **Readiness.** Atlas has no per-document "embedded" status API (its generated embeddings collection is documented as off-limits
  to applications). `ReadinessMonitor` therefore runs an *exact* `$vectorSearch` filtered to one document and marks it `READY` only
  when it returns **all** of that document's chunks; only then are the chunks flagged `ready: true`, which every retrieval requires.
  A document not queryable within `READINESS_TIMEOUT_SECONDS` becomes `FAILED` with a reason and its chunks are removed, so a
  document never looks ready early and never stays `PROCESSING` forever. Each probe embeds one short string (rate-limited
  tiers: keep the interval modest). Probes verify up to 10,000 chunks per document.
* **Citations.** Retrieved passages are numbered `[1]..[N]` in the prompt. In application code every `[n]` the model writes is
  checked against those passages: invented markers are removed, valid ones are renumbered by first use, and `citations` lists
  exactly the cited chunks (document, chunk, title, page for PDFs, section for Markdown, passage, excerpt, score). The model never
  supplies ids, titles or pages. Plain-text documents have no page number, and none is invented. If nothing is retrieved, a fixed
  notice is returned without calling the model; if retrieval or the model fails you get a 503, never an invented answer.
* **Async and CPU work.** Mongo and LLM calls are async. PDF parsing and tokenizing run in worker threads
  (`asyncio.to_thread`). Ingestion and evaluation use small bounded in-process queues (no Celery/Redis); a full queue returns 503.
* **Diagnostics (V5)** are measured with `time.perf_counter()` at the application. `retrievalLatencyMs` is the whole aggregation
  round trip, including `$rerank`, which Atlas runs inside the same command, so reranking latency is *not separately measurable*
  and omitted. Recall@K and MRR exist only in evaluation runs (they need relevance labels), never on a chat answer.
* **Chunking** is sized in tokens with `tiktoken` `cl100k_base`, an approximation of Voyage's tokenizer. Chunks never cross a PDF
  page or Markdown section and carry exact character offsets.
* **V5 configurations.** Changing the embedding model or quantization rebuilds an index, so a configuration is
  `{model, quantization, index}` defined server-side; clients pick an `id` and arbitrary model names are rejected. Only `default`
  ships (the quantization options in index definitions could not be verified against the docs). Add more via
  `EXTRA_RETRIEVAL_CONFIGURATIONS` after creating a matching index.

## API

Shared in v1–v5: `GET|POST /workspaces`, `GET /workspaces/{id}`, `GET /workspaces/{id}/documents`, `GET|POST /documents`
(multipart: `file`, `workspaceId`, optional `title`, `author`, `publicationYear`, `documentType`, `source`, `tags`),
`GET|DELETE /documents/{id}` (409 while processing), `GET|POST /conversations`, `GET|DELETE /conversations/{id}`.
Version-specific: `POST /chat` (v1–v5, each with its own request type), v4/v5 `GET /retrieval/options`, v5
`GET /retrieval/configurations`, v5 `POST|GET /evaluations` and `GET /evaluations/{id}`.

Chat request fields by version: V1 `question`, `workspaceId`, `conversationId`; V2 + `retrievalStrategy`
(`vector`/`text`/`hybrid`, default `hybrid`); V3 + `reranking` (`enabled`, `candidateCount`, `finalResultCount`); V4 + `filters`
(`publicationYear{min,max}`, `documentTypes`, `tags`; `workspaceId` becomes optional); V5 + `optimization`
(`embeddingConfiguration`, `quantization`, `diagnosticsEnabled`).

```bash
curl -s localhost:8080/api/v3/chat -H 'Content-Type: application/json' -d '{
  "question": "Compare the conclusions of these studies",
  "workspaceId": "6a0000000000000000000001",
  "retrievalStrategy": "hybrid",
  "reranking": { "enabled": true, "candidateCount": 30, "finalResultCount": 5 }
}'
```

```jsonc
{
  "conversationId": "…",
  "answer": "The studies reach several conclusions [1] [2].",
  "citations": [{ "reference": 1, "documentId": "…", "chunkId": "…", "title": "Nuclear Energy Review", "pageNumber": 12,
                  "sectionTitle": null, "passage": "…full chunk…", "excerpt": "…first 300 characters…", "score": 0.83 }],
  "retrieval": { "strategy": "hybrid", "rerankingEnabled": true, "candidateCount": 30, "finalResultCount": 5 },
  "diagnostics": null   // V5 only, when diagnosticsEnabled
}
```

Errors always look like `{timestamp, status, error, message, path[, details]}` (400 validation or unsupported field, 401, 403, 404,
409, 413, 503 for Atlas/index/embedding/rerank/LLM problems, and a generic 500 whose details are only logged).

## Tests

```bash
uv run pytest                 # unit + MongoDB integration (needs Docker); Atlas suite is skipped
uv run pytest tests/unit      # no Docker
uv run ruff check . && uv run ruff format --check .
ATLAS_TEST_URI=... ATLAS_TEST_DATABASE=research_it uv run pytest -m atlas   # live Atlas suite
```

* **Unit:** chunking, extraction (PDF/Markdown/text), citation resolution and context construction, metrics, request validation,
  and the generated Atlas pipelines (verifying `$vectorSearch`, `$search`, `$rankFusion`, `$rerank` shapes and that access control and
  filters sit inside the stages).
* **Integration (`-m integration`):** the real FastAPI app against a **real MongoDB** (Testcontainers `mongo:8.0`): workspaces,
  authorization and tenant isolation, upload and ingestion, readiness, conversations, version routing and request contracts, error
  shapes, CORS, evaluation. Only two things are replaced with controlled doubles: the Atlas-only search execution and the paid LLM call.
* **Atlas (`-m atlas`):** ingests a document, waits for `READY`, and runs vector, text, hybrid, filtered, cross-tenant and reranked
  retrieval against a real deployment.

## Known limitations

* **The Atlas-specific paths have not been run against a live Atlas cluster** (automated embedding, `$vectorSearch`, `$search`,
  `$rankFusion`, `$rerank`, and generated answers): none was available during development. They follow the current docs and are
  covered by pipeline-shape tests plus the opt-in Atlas suite. The rest of the app was exercised against a local MongoDB and the
  React client.
* Automated embedding and `$rerank` are Preview features; syntax and tiers may change.
* Conversation history is stored but not fed back into the prompt; each question is answered from fresh retrieval
  (conversational query rewriting is not implemented).
* Scanned PDFs (no text layer) fail extraction; there is no OCR. List endpoints are not paginated.
* Only the `default` retrieval configuration ships.
* Ids are MongoDB `ObjectId` strings (the Java backend uses UUID-style strings); the client treats ids as opaque.

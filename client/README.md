# Voyage Research: Research Intelligence Frontend (Part 1)

A React 19 + TypeScript + Vite + Tailwind CSS v4 frontend for a research assistant on MongoDB Atlas and Voyage AI.
This branch is **Part 1**: upload documents, ask questions, get answers with source citations. The Settings page lists
API versions V2–V5 greyed out as "Coming soon"; they are not implemented, and the client never calls them.
**The backend does not need to be running**: the app renders, navigates, and fails gracefully without it.

## Run it

```bash
npm install
npm run dev        # http://localhost:5173
npm run build      # type-check + production build
npm run test       # Vitest + React Testing Library (no backend needed)
```

## Environment variables

Copy `.env.example` to `.env`.

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8080` | Backend origin. Routes are `{base}/api/v1/...`. |
| `VITE_USE_MOCK_API` | `false` | `true` serves clearly-labelled demo data and makes no network calls. |
| `VITE_HEALTH_PATH` | *(empty)* | Optional health route (e.g. `/health`). Probed once on load and on Retry. If empty, connection status is derived from real requests. |

## Demo / mock mode

```bash
VITE_USE_MOCK_API=true npm run dev
```

A **Demo Mode** badge appears in the header. The mock transport (`src/mocks/`) is installed explicitly in `main.tsx`
via a dynamic import, so it is not loaded at all when the flag is off. It is **never** enabled as a fallback when
requests fail.

## Error handling

All requests go through `src/api/client.ts`, which maps failures to a typed `ApiError`:

| Situation | `ApiErrorType` | Message |
|---|---|---|
| Backend unreachable | `NETWORK_ERROR` | Unable to connect to the research API. Check that the backend is running. |
| 404 | `NOT_FOUND` | This feature is not available in the selected API version yet. |
| 405 | `METHOD_NOT_ALLOWED` | This operation is not supported by the current API. |
| 401 / 403 | `UNAUTHORIZED` / `FORBIDDEN` | Plain access messages; no server details. |
| 5xx | `SERVER_ERROR` | The research service encountered an error. Please try again. |
| Timeout | `TIMEOUT` | The request took too long. Please try again. |
| Bad/unexpected body | `INVALID_RESPONSE` | The API returned an unexpected response. |

User cancellation (the Stop button) is distinct from timeouts and is not reported as an error. Response bodies are
validated with type guards (`src/api/guards.ts`) at the API boundary. Connection status (Connected / Unavailable /
Checking) is derived from real requests: any HTTP response, even a 404, means the server is up; only network failures
and timeouts mark it unavailable. There is no polling; **Retry** re-runs the initial loads once.

## Backend contract

The backend lives in [`../server-python`](../server-python/README.md). All routes are under `/api/v1`. The wire
format is declared in one place, `src/api/guards.ts` (types, guards, and mappers to the UI models), and
`src/api/serverContract.test.ts` checks it against example server responses.

| Method | Path | Notes |
|---|---|---|
| `POST` | `/chat` | `{ question, workspaceId?, conversationId? }` → `{ conversationId, answer, citations[{documentId, chunkId, title, pageNumber?, sectionTitle?, passage, score?}] }` |
| `GET` | `/workspaces` | the single research library |
| `GET` / `POST` | `/documents` | `POST` is multipart (`file`) → `201`; `processingStatus` is `UPLOADING`, `PROCESSING`, `READY` or `FAILED` |
| `GET` / `DELETE` | `/documents/:id` | document / `204` (`409` while processing) |
| `GET` | `/conversations`, `/conversations/:id` | summaries / conversation with `messages[{ role: "USER" or "ASSISTANT", ... }]` |
| `DELETE` | `/conversations/:id` | `204` |

Documents become `READY` only after Atlas finishes embedding them, which can take a while, so the library has a
Refresh button (it never polls). Accepted uploads: PDF, `.txt`, `.md`, up to 25 MB.

## Connecting the backend

1. Start the backend (see `../server-python/README.md`) and set `VITE_API_BASE_URL` if it is not on `http://localhost:8080`. The server allows `http://localhost:5173` by default.
2. Leave `VITE_USE_MOCK_API=false` and restart `npm run dev`.
3. Open **Settings → Connection** to see the status and the exact routes the client calls.

## Project layout

```
src/api/         client (fetch, errors, timeouts, cancellation), per-resource modules, guards
src/config/      API version list and endpoints, env helpers
src/context/     Connection, Workspace, Conversations, Citation
src/hooks/       useChat, useDocuments, useApiResource
src/components/  layout, chat, documents, citations, settings, common
src/mocks/       demo transport + data (separate from production API modules)
```

## Notes

- Persisted in `localStorage`: sidebar state only. Never documents or credentials.
- PDF preview is not implemented; the citation panel shows the returned passage and metadata, and an informative
  state if full document details can't be loaded.

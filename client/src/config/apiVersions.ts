export interface ApiVersionInfo {
  id: string;
  label: string;
  name: string;
  capability: string;
  description: string;
  /** Only implemented versions can be selected; the rest are shown greyed out. */
  available: boolean;
}

export const API_VERSION_INFO: readonly ApiVersionInfo[] = [
  {
    id: "v1",
    label: "V1",
    name: "Foundations",
    capability: "Automated embeddings and cited answers",
    description: "Ask questions about your documents and get answers with source citations.",
    available: true,
  },
  {
    id: "v2",
    label: "V2",
    name: "Hybrid Search",
    capability: "Vector, lexical, and hybrid retrieval",
    description: "Choose between semantic, keyword, or hybrid retrieval for each question.",
    available: false,
  },
  {
    id: "v3",
    label: "V3",
    name: "Reranking",
    capability: "Native Voyage reranking",
    description: "Retrieve a wider candidate set, then rerank to the most relevant passages.",
    available: false,
  },
  {
    id: "v4",
    label: "V4",
    name: "Multi-Tenant Retrieval",
    capability: "Workspace and metadata filtering",
    description: "Scope retrieval to a workspace and filter by year, document type, and tags.",
    available: false,
  },
  {
    id: "v5",
    label: "V5",
    name: "Optimization",
    capability: "Retrieval quality, cost, and latency",
    description: "Tune embeddings and quantization, and inspect retrieval diagnostics.",
    available: false,
  },
];

/** The one implemented version. Every request goes to `/api/v1/...`. */
export const ACTIVE_VERSION = API_VERSION_INFO[0]!;
export const API_PREFIX = `/api/${ACTIVE_VERSION.id}`;

/** The routes the frontend calls. Shown in Settings and documented in the README. */
export const EXPECTED_ENDPOINTS: readonly { method: string; path: string; purpose: string }[] = [
  { method: "POST", path: `${API_PREFIX}/chat`, purpose: "Ask a question" },
  { method: "GET", path: `${API_PREFIX}/conversations`, purpose: "List conversations" },
  { method: "GET", path: `${API_PREFIX}/conversations/:id`, purpose: "Load a conversation" },
  { method: "DELETE", path: `${API_PREFIX}/conversations/:id`, purpose: "Delete a conversation" },
  { method: "GET", path: `${API_PREFIX}/documents`, purpose: "List documents" },
  { method: "POST", path: `${API_PREFIX}/documents`, purpose: "Upload a document (multipart)" },
  { method: "GET", path: `${API_PREFIX}/documents/:id`, purpose: "Document details" },
  { method: "DELETE", path: `${API_PREFIX}/documents/:id`, purpose: "Delete a document" },
  { method: "GET", path: `${API_PREFIX}/workspaces`, purpose: "List workspaces" },
];

export function isMockApiEnabled(): boolean {
  return import.meta.env.VITE_USE_MOCK_API === "true";
}

export function getApiBaseUrl(): string {
  return (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8080").replace(/\/+$/, "");
}

export function getHealthPath(): string | null {
  const p = import.meta.env.VITE_HEALTH_PATH?.trim();
  return p ? (p.startsWith("/") ? p : `/${p}`) : null;
}

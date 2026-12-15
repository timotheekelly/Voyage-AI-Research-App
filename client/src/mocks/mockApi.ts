import type { Transport, TransportRequest, TransportResponse } from "../api/client";
import { createCancellation } from "../api/errors";
import type { ServerChatResponse, ServerCitation, ServerConversation, ServerDocument } from "../api/guards";
import type { ChatParams } from "../api/chat";
import type { DocumentRecord } from "../types/document";
import { API_PREFIX } from "../config/apiVersions";
import { MOCK_CHUNKS, MOCK_DOCUMENTS, MOCK_WORKSPACES } from "./mockData";

/**
 * Development-only mock transport. It lives outside the production API modules and is installed explicitly by
 * main.tsx when VITE_USE_MOCK_API=true. Responses use the same wire format as the real backend.
 */

interface MockState {
  documents: DocumentRecord[];
  conversations: ServerConversation[];
}
let state: MockState | undefined;
function getState(): MockState {
  return (state ??= { documents: structuredClone(MOCK_DOCUMENTS), conversations: [] });
}

export function resetMockState(): void {
  state = undefined;
}

const json = (status: number, body?: unknown): TransportResponse => ({ status, body });

function delay(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(createCancellation());
    const t = setTimeout(resolve, ms);
    signal.addEventListener(
      "abort",
      () => {
        clearTimeout(t);
        reject(createCancellation());
      },
      { once: true },
    );
  });
}

function toServerDocument(d: DocumentRecord): ServerDocument {
  return {
    id: d.id,
    workspaceId: d.workspaceId,
    title: d.title,
    filename: d.fileName,
    author: d.metadata?.author,
    publicationYear: d.metadata?.publicationYear,
    documentType: d.metadata?.documentType,
    tags: d.metadata?.tags,
    processingStatus: d.status.toUpperCase(),
    failureReason: d.failureReason,
    sizeBytes: d.sizeBytes,
    pageCount: d.pageCount,
    uploadedAt: d.uploadedAt,
  };
}

function tokens(text: string): string[] {
  return text.toLowerCase().split(/[^a-z0-9]+/).filter((w) => w.length > 3);
}

function handleChat(payload: ChatParams): ServerChatResponse {
  const s = getState();
  const readyIds = new Set(s.documents.filter((d) => d.status === "ready").map((d) => d.id));
  const q = tokens(payload.question);

  // Rank by shared words: a stand-in for vector search, in Demo Mode only.
  const scored = MOCK_CHUNKS.filter((c) => readyIds.has(c.documentId))
    .map((c, i) => ({ c, score: q.filter((w) => c.passage.toLowerCase().includes(w)).length + 1 / (i + 2) }))
    .sort((a, b) => b.score - a.score);
  const chosen = scored.slice(0, 3).map((x) => x.c);

  const citations: ServerCitation[] = chosen.map((c) => ({
    documentId: c.documentId,
    chunkId: c.chunkId,
    title: s.documents.find((d) => d.id === c.documentId)?.title ?? "Untitled",
    pageNumber: c.pageNumber,
    passage: c.passage,
  }));

  let answer: string;
  if (citations.length === 0) {
    answer = "I couldn't find anything in the documents available to you that answers this question, so I can't answer it reliably.\n\n_Demo response._";
  } else {
    const bullets = citations.map((c, i) => `- ${c.passage.split(". ")[0]?.replace(/\.$/, "")}. [${i + 1}]`).join("\n");
    answer = [
      `## Summary`,
      `Across the retrieved sources, the main points relevant to your question are:`,
      bullets,
      `| Source | Page |\n| --- | --- |\n${citations.map((c, i) => `| [${i + 1}] ${c.title} | ${c.pageNumber ?? "–"} |`).join("\n")}`,
      `_Demo response generated from sample data, not from a real backend._`,
    ].join("\n\n");
  }

  const now = new Date().toISOString();
  let conv = s.conversations.find((c) => c.id === payload.conversationId);
  if (!conv) {
    conv = {
      id: `demo-conv-${s.conversations.length + 1}-${Date.now()}`,
      title: payload.question.slice(0, 60),
      updatedAt: now,
      createdAt: now,
      workspaceId: payload.workspaceId ?? MOCK_WORKSPACES[0]?.id,
      messages: [],
    };
    s.conversations.unshift(conv);
  }
  const messageId = `demo-msg-${Date.now()}`;
  conv.updatedAt = now;
  conv.messages.push(
    { id: `${messageId}-q`, role: "USER", content: payload.question },
    { id: messageId, role: "ASSISTANT", content: answer, citations },
  );
  return { conversationId: conv.id, answer, citations };
}

async function route(req: TransportRequest): Promise<TransportResponse> {
  // Anything outside /api/v1 is the health check.
  if (!req.path.startsWith(API_PREFIX)) return json(200, { status: "ok", mode: "demo" });

  const [resource, id] = req.path.slice(API_PREFIX.length).split("/").filter(Boolean);
  const s = getState();

  switch (resource) {
    case "workspaces":
      return req.method === "GET" ? json(200, MOCK_WORKSPACES) : json(405);

    case "documents": {
      if (!id) {
        if (req.method === "GET") {
          return json(200, s.documents.map(toServerDocument));
        }
        if (req.method === "POST") {
          const file = req.formData?.get("file");
          if (!(file instanceof File)) return json(400);
          const doc: DocumentRecord = {
            id: `demo-doc-up-${Date.now()}`,
            title: file.name.replace(/\.[^.]+$/, ""),
            status: "processing",
            workspaceId: (req.formData?.get("workspaceId") as string | null) ?? undefined,
            fileName: file.name,
            sizeBytes: file.size,
            uploadedAt: new Date().toISOString(),
          };
          s.documents.unshift(doc);
          return json(201, toServerDocument(doc));
        }
        return json(405);
      }
      const doc = s.documents.find((d) => d.id === id);
      if (!doc) return json(404);
      if (req.method === "GET") return json(200, toServerDocument(doc));
      if (req.method === "DELETE") {
        s.documents = s.documents.filter((d) => d.id !== id);
        return json(204);
      }
      return json(405);
    }

    case "conversations": {
      if (!id) {
        if (req.method !== "GET") return json(405);
        return json(200, s.conversations.map(({ messages: _m, ...summary }) => summary));
      }
      const conv = s.conversations.find((c) => c.id === id);
      if (!conv) return json(404);
      if (req.method === "GET") return json(200, conv);
      if (req.method === "DELETE") {
        s.conversations = s.conversations.filter((c) => c.id !== id);
        return json(204);
      }
      return json(405);
    }

    case "chat": {
      if (req.method !== "POST") return json(405);
      const body = req.body as ChatParams | undefined;
      if (!body || typeof body.question !== "string" || !body.question.trim()) return json(400);
      return json(200, handleChat(body));
    }

    default:
      return json(404);
  }
}

export const mockTransport: Transport = async (req) => {
  await delay(350 + Math.random() * 400, req.signal);
  return route(req);
};

import { describe, expect, it } from "vitest";
import { sendChat } from "./chat";
import { setTransport } from "./client";
import { getConversation } from "./conversations";
import { listDocuments } from "./documents";
import { ApiError } from "./errors";
import { listWorkspaces } from "./workspaces";

/**
 * Fixtures below follow the Part 1 server's responses, so these tests fail if the client's wire-format guards or
 * mappers drift from the API.
 */
const workspaces = [{ id: "6a0000000000000000000001", name: "Research Library", description: "The default research library", createdAt: "2026-11-12T16:32:39.231Z" }];
const document = {
  id: "6a00000000000000000000d1", workspaceId: "6a0000000000000000000001", title: "notes", filename: "notes.md", contentType: "text/markdown",
  author: "A. Researcher", publicationYear: 2024, documentType: "document", tags: ["energy", "nuclear"],
  processingStatus: "PROCESSING", sizeBytes: 16243, pageCount: 1, chunkCount: 14, uploadedAt: "2026-11-12T16:32:39.840Z",
};

function respond(routes: Record<string, unknown>) {
  setTransport(async (req) => {
    const body = routes[`${req.method} ${req.path}`];
    return body === undefined ? { status: 404, body: undefined } : { status: 200, body };
  });
}

describe("client ↔ server wire contract", () => {
  it("maps workspaces and documents", async () => {
    respond({ "GET /api/v1/workspaces": workspaces, "GET /api/v1/documents": [document] });
    expect(await listWorkspaces()).toEqual([{ id: "6a0000000000000000000001", name: "Research Library", description: "The default research library" }]);
    const [doc] = await listDocuments("6a0000000000000000000001");
    expect(doc).toMatchObject({
      id: "6a00000000000000000000d1", status: "processing", fileName: "notes.md", pageCount: 1,
      metadata: { author: "A. Researcher", publicationYear: 2024, tags: ["energy", "nuclear"] },
    });
  });

  it("maps a chat answer: citation title, section and page, no message id from the server", async () => {
    respond({
      "POST /api/v1/chat": {
        conversationId: "conversation-1", answer: "Finding [1].",
        citations: [{ reference: 1, documentId: "d1", chunkId: "d1-chunk-2", title: "Doc One", pageNumber: 7, sectionTitle: "Results", passage: "Passage.", excerpt: "Passage.", score: 0.91 }],
      },
    });
    const res = await sendChat({ question: "q", workspaceId: "w" });
    expect(res.citations[0]).toMatchObject({ documentTitle: "Doc One", chunkId: "d1-chunk-2", pageNumber: 7, sectionTitle: "Results" });
    expect(res.messageId).toBeTruthy();
  });

  it("maps stored conversations (uppercase roles)", async () => {
    respond({
      "GET /api/v1/conversations/c1": {
        id: "c1", workspaceId: "w", title: "T", createdAt: "2026-11-12T10:00:00Z", updatedAt: "2026-11-12T10:01:00Z",
        messages: [
          { id: "m1", role: "USER", content: "Q", citations: [], createdAt: "2026-11-12T10:00:00Z" },
          { id: "m2", role: "ASSISTANT", content: "A [1]", citations: [{ documentId: "d", chunkId: "c", title: "Doc", passage: "p" }], createdAt: "2026-11-12T10:00:01Z" },
        ],
      },
    });
    const conv = await getConversation("c1");
    expect(conv.messages.map((m) => m.role)).toEqual(["user", "assistant"]);
    expect(conv.messages[1]?.citations?.[0]?.documentTitle).toBe("Doc");
  });

  it("surfaces the server's structured 503 as a service error without inventing an answer", async () => {
    setTransport(async () => ({
      status: 503,
      body: { timestamp: "t", status: 503, error: "SEARCH_UNAVAILABLE", message: "Atlas Search is not available.", path: "/api/v1/chat" },
    }));
    const err = await sendChat({ question: "q" }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).type).toBe("SERVER_ERROR");
  });
});

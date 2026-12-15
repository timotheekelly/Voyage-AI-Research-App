import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { setTransport } from "../api/client";
import { Providers, ok } from "../test/utils";
import { useChat } from "./useChat";

const chatBody = {
  conversationId: "c1",
  answer: "Answer [1]",
  citations: [{ documentId: "d1", title: "Doc", chunkId: "k1", passage: "p" }],
};

function setup() {
  return renderHook(() => ({ chat: useChat({}) }), { wrapper: Providers });
}

describe("useChat", () => {
  it("shows an error message (and no fake answer) when the backend is offline", async () => {
    setTransport(async () => {
      throw new TypeError("offline");
    });
    const { result } = setup();
    await act(() => result.current.chat.send("hello"));
    const assistant = result.current.chat.messages.find((m) => m.role === "assistant");
    expect(assistant?.status).toBe("error");
    expect(assistant?.content).toBe("");
    expect(assistant?.error).toBe("Unable to connect to the research API. Check that the backend is running.");
  });

  it("shows the 404 message for a missing endpoint", async () => {
    setTransport(async () => ({ status: 404, body: undefined }));
    const { result } = setup();
    await act(() => result.current.chat.send("hello"));
    expect(result.current.chat.messages[1]?.error).toBe("This feature is not available in the selected API version yet.");
  });

  it("shows the invalid response message for malformed data", async () => {
    setTransport(async (req) => (req.method === "POST" ? ok({ nope: true }) : { status: 404, body: undefined }));
    const { result } = setup();
    await act(() => result.current.chat.send("hello"));
    expect(result.current.chat.messages[1]?.error).toBe("The API returned an unexpected response.");
  });

  it("blocks duplicate submissions while a request is pending", async () => {
    let posts = 0;
    let release: () => void = () => undefined;
    setTransport(async (req) => {
      if (req.method !== "POST") return { status: 404, body: undefined };
      posts++;
      await new Promise<void>((r) => (release = r));
      return ok(chatBody);
    });
    const { result } = setup();
    act(() => void result.current.chat.send("one"));
    act(() => void result.current.chat.send("two"));
    expect(posts).toBe(1);
    await act(async () => release());
    await waitFor(() => expect(result.current.chat.pending).toBe(false));
  });

  it("marks a user-cancelled request as cancelled", async () => {
    setTransport(
      (req) =>
        new Promise((_, reject) => {
          if (req.method !== "POST") return reject(new TypeError("x"));
          req.signal.addEventListener("abort", () => reject(new DOMException("a", "AbortError")));
        }),
    );
    const { result } = setup();
    act(() => void result.current.chat.send("hello"));
    act(() => result.current.chat.cancel());
    await waitFor(() => expect(result.current.chat.messages[1]?.status).toBe("cancelled"));
  });
});

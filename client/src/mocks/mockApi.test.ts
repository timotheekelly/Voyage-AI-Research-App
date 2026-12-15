import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { sendChat } from "../api/chat";
import { setTransport } from "../api/client";
import { listConversations } from "../api/conversations";
import { listDocuments } from "../api/documents";
import { ApiError } from "../api/errors";
import { listWorkspaces } from "../api/workspaces";
import { isMockApiEnabled } from "../config/apiVersions";
import { mockTransport, resetMockState } from "./mockApi";

/** Runs a call that uses the mock's artificial latency under fake timers. */
async function run<T>(fn: () => Promise<T>): Promise<T> {
  const p = fn();
  p.catch(() => undefined); // avoid an unhandled rejection while timers advance
  await vi.advanceTimersByTimeAsync(1500);
  return p;
}

describe("mock mode", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    resetMockState();
    setTransport(mockTransport);
  });
  afterEach(() => vi.useRealTimers());

  it("is only enabled by the explicit env flag", () => {
    expect(isMockApiEnabled()).toBe(false);
    vi.stubEnv("VITE_USE_MOCK_API", "true");
    expect(isMockApiEnabled()).toBe(true);
    vi.stubEnv("VITE_USE_MOCK_API", "false");
    expect(isMockApiEnabled()).toBe(false);
    vi.unstubAllEnvs();
  });

  it("serves one sample library with sample documents", async () => {
    expect(await run(() => listWorkspaces())).toHaveLength(1);
    expect((await run(() => listDocuments(undefined))).length).toBeGreaterThan(0);
  });

  it("answers with citations from ready sample documents and saves the conversation", async () => {
    const res = await run(() => sendChat({ question: "nuclear energy costs" }));
    expect(res.citations.length).toBeGreaterThan(0);
    expect(res.answer).toMatch(/Demo response/);
    expect(await run(() => listConversations(undefined))).toHaveLength(1);
  });
});

describe("without mock mode", () => {
  it("uses real HTTP and never falls back to mock data when the backend fails", async () => {
    const fetchSpy = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    vi.stubGlobal("fetch", fetchSpy);
    const err = await listWorkspaces().catch((e: unknown) => e);
    expect(fetchSpy).toHaveBeenCalledOnce();
    expect(String(fetchSpy.mock.calls[0]?.[0])).toBe("http://localhost:8080/api/v1/workspaces");
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).type).toBe("NETWORK_ERROR");
    vi.unstubAllGlobals();
  });
});

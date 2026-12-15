import type { ChatResponse } from "../types/chat";
import { apiClient } from "./client";
import { isServerChatResponse, toChatResponse } from "./guards";

export interface ChatParams {
  question: string;
  workspaceId?: string;
  conversationId?: string;
}

/** POST /api/v1/chat. Only the V1 fields are sent. */
export async function sendChat(params: ChatParams, signal?: AbortSignal): Promise<ChatResponse> {
  const body = {
    question: params.question,
    ...(params.workspaceId ? { workspaceId: params.workspaceId } : {}),
    ...(params.conversationId ? { conversationId: params.conversationId } : {}),
  };
  return toChatResponse(await apiClient.post("/chat", body, isServerChatResponse, { signal, timeoutMs: 90_000 }));
}

import type { Conversation, ConversationSummary } from "../types/chat";
import { apiClient } from "./client";
import { isServerConversation, isServerConversationList, toConversation, toConversationSummary } from "./guards";

export async function listConversations(workspaceId: string | undefined, signal?: AbortSignal): Promise<ConversationSummary[]> {
  const res = await apiClient.get("/conversations", isServerConversationList, { signal, query: { workspaceId } });
  return res.map(toConversationSummary);
}

export async function getConversation(id: string, signal?: AbortSignal): Promise<Conversation> {
  return toConversation(await apiClient.get(`/conversations/${encodeURIComponent(id)}`, isServerConversation, { signal }));
}

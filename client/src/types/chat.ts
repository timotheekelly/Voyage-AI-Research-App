import type { DocumentMetadata } from "./document";

export interface Citation {
  documentId: string;
  documentTitle: string;
  chunkId: string;
  pageNumber?: number;
  sectionTitle?: string;
  passage: string;
  metadata?: DocumentMetadata;
}

export interface ChatResponse {
  conversationId: string;
  messageId: string;
  answer: string;
  citations: Citation[];
}

export type MessageStatus = "complete" | "pending" | "error" | "cancelled";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: MessageStatus;
  citations?: Citation[];
  error?: string;
  /** The question that produced this assistant message; used for Retry. */
  question?: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  updatedAt: string;
  workspaceId?: string;
}

export interface StoredMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
}

export interface Conversation extends ConversationSummary {
  messages: StoredMessage[];
}

import type { DocumentRecord } from "../types/document";
import { apiClient } from "./client";
import { isServerDocument, isServerDocumentList, toDocument } from "./guards";

export async function listDocuments(workspaceId: string | undefined, signal?: AbortSignal): Promise<DocumentRecord[]> {
  const res = await apiClient.get("/documents", isServerDocumentList, { signal, query: { workspaceId } });
  return res.map(toDocument);
}

export async function getDocument(id: string, signal?: AbortSignal): Promise<DocumentRecord> {
  return toDocument(await apiClient.get(`/documents/${encodeURIComponent(id)}`, isServerDocument, { signal }));
}

export async function uploadDocument(file: File, workspaceId: string | undefined, signal?: AbortSignal): Promise<DocumentRecord> {
  const form = new FormData();
  form.append("file", file);
  if (workspaceId) form.append("workspaceId", workspaceId);
  return toDocument(await apiClient.upload("/documents", form, isServerDocument, { signal }));
}

export function deleteDocument(id: string, signal?: AbortSignal): Promise<void> {
  return apiClient.delete(`/documents/${encodeURIComponent(id)}`, { signal });
}

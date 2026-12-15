import type { Workspace } from "../types/workspace";
import { apiClient } from "./client";
import { isServerWorkspaceList, toWorkspace } from "./guards";

export async function listWorkspaces(signal?: AbortSignal): Promise<Workspace[]> {
  return (await apiClient.get("/workspaces", isServerWorkspaceList, { signal })).map(toWorkspace);
}

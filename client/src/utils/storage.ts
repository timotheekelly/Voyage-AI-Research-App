/** localStorage wrappers that never throw (private mode, blocked storage, corrupt JSON). */
export const STORAGE_KEYS = {
  sidebarCollapsed: "vra.sidebarCollapsed",
} as const;

export function readStorage(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writeStorage(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* ignore */
  }
}

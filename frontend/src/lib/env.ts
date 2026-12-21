const DEFAULT_API_URL = "http://localhost:8000";
const DEFAULT_WS_URL = "ws://localhost:8000";

function stripTrailingSlash(url: string): string {
  return url.replace(/\/+$/, "");
}

export const clientEnv = {
  apiUrl: stripTrailingSlash(import.meta.env.VITE_API_URL || DEFAULT_API_URL),
  wsUrl: stripTrailingSlash(import.meta.env.VITE_WS_URL || DEFAULT_WS_URL),
} as const;

import type {
  AskResponse,
  CommentaryListResponse,
  InningsSummaryListResponse,
  InningsSummaryResponse,
} from "../types/ai";
import type {
  AuthResponse,
  AuthUser,
  ChatHistoryResponse,
  ChatMessageItem,
  LeaderboardResponse,
  MyPredictionsResponse,
  PredictionCreatePayload,
  PredictionItem,
} from "../types/engagement";
import type {
  BallEvent,
  BallsReplayResponse,
  MatchDetailResponse,
  MatchesListResponse,
} from "../types/match";
import { clientEnv } from "./env";

export class ApiError extends Error {
  readonly status: number;
  readonly retryAfter: number | null;

  constructor(status: number, message: string, retryAfter: number | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfter = retryAfter;
  }
}

export function formatUserFacingError(
  err: unknown,
  fallback = "Unable to complete request. Please try again.",
): string {
  if (err instanceof ApiError) {
    if (err.status === 401) return "Your session expired. Please sign in again.";
    if (err.status === 403) return "You do not have permission to perform this action.";
    if (err.status === 404) return err.message || "The requested resource was not found.";
    if (err.status === 503) return err.message || "Service is temporarily unavailable.";
    if (err.status >= 500) return "Server error occurred. Please try again shortly.";
    return err.message || fallback;
  }
  if (err instanceof TypeError) {
    return "Network unavailable. Please check your connection and try again.";
  }
  if (err instanceof Error && /failed to fetch|network/i.test(err.message)) {
    return "Network unavailable. Please check your connection and try again.";
  }
  return err instanceof Error && err.message ? err.message : fallback;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  token?: string | null;
  signal?: AbortSignal;
}

function parseRetryAfter(headerValue: string | null): number | null {
  if (!headerValue) return null;
  const parsed = Number.parseInt(headerValue, 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

async function fetchJson<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const url = `${clientEnv.apiUrl}${path}`;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }

  const res = await fetch(url, {
    method: options.method ?? "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  });

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody: unknown = await res.json();
      if (
        typeof errBody === "object" &&
        errBody !== null &&
        "detail" in errBody &&
        typeof (errBody as { detail: unknown }).detail === "string"
      ) {
        detail = (errBody as { detail: string }).detail;
      }
    } catch {
      // Ignore non-JSON error body and keep HTTP status message.
    }
    throw new ApiError(res.status, detail, parseRetryAfter(res.headers.get("Retry-After")));
  }

  return (await res.json()) as T;
}

export function isValidBallEvent(value: unknown): value is BallEvent {
  if (typeof value !== "object" || value === null) return false;
  const obj = value as Record<string, unknown>;
  return (
    obj.type === "ball" &&
    typeof obj.seq === "number" &&
    Number.isInteger(obj.seq) &&
    obj.seq >= 1 &&
    typeof obj.matchId === "string" &&
    typeof obj.scoreboard === "object" &&
    obj.scoreboard !== null
  );
}

// --- Match APIs (M06) ---

export async function fetchMatches(signal?: AbortSignal): Promise<MatchesListResponse> {
  const data = await fetchJson<MatchesListResponse>("/api/matches", { signal });
  if (!data || !Array.isArray(data.matches)) {
    throw new ApiError(502, "Malformed matches response payload.");
  }
  return data;
}

export async function fetchMatchDetail(
  matchId: string,
  signal?: AbortSignal,
): Promise<MatchDetailResponse> {
  const encoded = encodeURIComponent(matchId);
  const data = await fetchJson<MatchDetailResponse>(`/api/matches/${encoded}`, { signal });
  if (!data || typeof data.id !== "string" || !Array.isArray(data.innings)) {
    throw new ApiError(502, "Malformed match detail payload.");
  }
  return data;
}

export async function fetchMatchBallsSince(
  matchId: string,
  since: number,
  signal?: AbortSignal,
): Promise<BallsReplayResponse> {
  const encoded = encodeURIComponent(matchId);
  const safeSince = Math.max(0, Math.floor(since));
  const data = await fetchJson<BallsReplayResponse>(
    `/api/matches/${encoded}/balls?since=${safeSince}`,
    { signal },
  );
  if (!data || !Array.isArray(data.balls)) {
    throw new ApiError(502, "Malformed replay balls payload.");
  }
  return data;
}

// --- Auth APIs (M03) ---

export async function signupUser(
  email: string,
  password: string,
  name: string,
): Promise<AuthResponse> {
  return fetchJson<AuthResponse>("/api/auth/signup", {
    method: "POST",
    body: { email, password, name },
  });
}

export async function loginUser(email: string, password: string): Promise<AuthResponse> {
  return fetchJson<AuthResponse>("/api/auth/login", {
    method: "POST",
    body: { email, password },
  });
}

export async function fetchCurrentUser(token: string, signal?: AbortSignal): Promise<AuthUser> {
  return fetchJson<AuthUser>("/api/auth/me", { token, signal });
}

// --- Predictions & Leaderboard APIs (M08) ---

export async function submitPrediction(
  matchId: string,
  payload: PredictionCreatePayload,
  token: string,
): Promise<PredictionItem> {
  const encoded = encodeURIComponent(matchId);
  return fetchJson<PredictionItem>(`/api/matches/${encoded}/predictions`, {
    method: "POST",
    body: payload,
    token,
  });
}

export async function fetchMyPredictions(
  matchId: string,
  token: string,
  signal?: AbortSignal,
): Promise<MyPredictionsResponse> {
  const encoded = encodeURIComponent(matchId);
  const data = await fetchJson<MyPredictionsResponse>(`/api/matches/${encoded}/predictions/me`, {
    token,
    signal,
  });
  if (!data || !Array.isArray(data.predictions)) {
    throw new ApiError(502, "Malformed predictions response payload.");
  }
  return data;
}

export async function fetchLeaderboard(
  matchId: string,
  signal?: AbortSignal,
): Promise<LeaderboardResponse> {
  const encoded = encodeURIComponent(matchId);
  const data = await fetchJson<LeaderboardResponse>(`/api/matches/${encoded}/leaderboard`, {
    signal,
  });
  if (!data || !Array.isArray(data.entries)) {
    throw new ApiError(502, "Malformed leaderboard response payload.");
  }
  return data;
}

// --- Fan Chat APIs (M09 / M10) ---

export async function fetchChatHistory(
  matchId: string,
  limit = 50,
  signal?: AbortSignal,
): Promise<ChatHistoryResponse> {
  const encoded = encodeURIComponent(matchId);
  const safeLimit = Math.max(1, Math.min(200, Math.floor(limit)));
  const data = await fetchJson<ChatHistoryResponse>(
    `/api/matches/${encoded}/chat?limit=${safeLimit}`,
    { signal },
  );
  if (!data || !Array.isArray(data.messages)) {
    throw new ApiError(502, "Malformed chat history response payload.");
  }
  return data;
}

export async function postChatMessage(
  matchId: string,
  text: string,
  token: string,
): Promise<ChatMessageItem> {
  const encoded = encodeURIComponent(matchId);
  return fetchJson<ChatMessageItem>(`/api/matches/${encoded}/chat`, {
    method: "POST",
    body: { text },
    token,
  });
}

// --- AI Commentary, Ask the Match & Innings Summaries (M11 / M12 / M13) ---

export async function fetchMatchCommentary(
  matchId: string,
  limit = 50,
  signal?: AbortSignal,
): Promise<CommentaryListResponse> {
  const encoded = encodeURIComponent(matchId);
  const safeLimit = Math.max(1, Math.min(200, Math.floor(limit)));
  const data = await fetchJson<CommentaryListResponse>(
    `/api/matches/${encoded}/commentary?limit=${safeLimit}`,
    { signal },
  );
  if (!data || !Array.isArray(data.commentary)) {
    throw new ApiError(502, "Malformed commentary response payload.");
  }
  return data;
}

export interface CommentaryEnhanceResponse {
  matchId: string;
  upgraded: number;
  rejected: number;
  commentary: CommentaryListResponse["commentary"];
}

export async function enhanceMatchCommentary(
  matchId: string,
  signal?: AbortSignal,
): Promise<CommentaryEnhanceResponse> {
  const encoded = encodeURIComponent(matchId);
  const data = await fetchJson<CommentaryEnhanceResponse>(
    `/api/matches/${encoded}/commentary/enhance`,
    { method: "POST", signal },
  );
  if (!data || !Array.isArray(data.commentary)) {
    throw new ApiError(502, "Malformed commentary enhancement response.");
  }
  return data;
}

export async function askMatchQuestion(
  matchId: string,
  question: string,
  signal?: AbortSignal,
): Promise<AskResponse> {
  const encoded = encodeURIComponent(matchId);
  const data = await fetchJson<AskResponse>(`/api/matches/${encoded}/ask`, {
    method: "POST",
    body: { question },
    signal,
  });
  if (!data || typeof data.answer !== "string") {
    throw new ApiError(502, "Malformed Ask the Match response payload.");
  }
  return data;
}

export async function fetchMatchSummaries(
  matchId: string,
  signal?: AbortSignal,
): Promise<InningsSummaryListResponse> {
  const encoded = encodeURIComponent(matchId);
  const data = await fetchJson<InningsSummaryListResponse>(`/api/matches/${encoded}/summaries`, {
    signal,
  });
  if (!data || !Array.isArray(data.summaries)) {
    throw new ApiError(502, "Malformed innings summaries response payload.");
  }
  return data;
}

export async function generateInningsSummary(
  matchId: string,
  inningsNo: 1 | 2,
  cycle?: number,
  signal?: AbortSignal,
): Promise<InningsSummaryResponse> {
  const encoded = encodeURIComponent(matchId);
  const body = cycle !== undefined ? { cycle } : {};
  const data = await fetchJson<InningsSummaryResponse>(
    `/api/matches/${encoded}/innings/${inningsNo}/summary`,
    { method: "POST", body, signal },
  );
  if (!data || !Array.isArray(data.highlights)) {
    throw new ApiError(502, "Malformed innings summary response payload.");
  }
  return data;
}

// --- Web Push Notifications (M24) ---

export interface PushConfig {
  enabled: boolean;
  vapidPublicKey: string | null;
}

export interface NotificationPreferences {
  enabled: boolean;
  wickets: boolean;
  inningsComplete: boolean;
  matchComplete: boolean;
  mutedMatches: string[];
}

export interface PushSubscriptionSummary {
  id: string;
  endpointHost: string;
  enabled: boolean;
  createdAt: string;
}

export async function fetchPushConfig(signal?: AbortSignal): Promise<PushConfig> {
  return fetchJson<PushConfig>("/api/push/config", { signal });
}

export async function fetchPushPreferences(
  token: string,
  signal?: AbortSignal,
): Promise<NotificationPreferences> {
  return fetchJson<NotificationPreferences>("/api/push/preferences", { token, signal });
}

export async function updatePushPreferences(
  token: string,
  prefs: NotificationPreferences,
): Promise<NotificationPreferences> {
  return fetchJson<NotificationPreferences>("/api/push/preferences", {
    method: "PUT",
    body: prefs,
    token,
  });
}

export async function fetchPushSubscriptions(
  token: string,
  signal?: AbortSignal,
): Promise<PushSubscriptionSummary[]> {
  const data = await fetchJson<{ subscriptions: PushSubscriptionSummary[] }>(
    "/api/push/subscriptions",
    { token, signal },
  );
  return data.subscriptions;
}

export async function registerPushSubscription(
  token: string,
  subscription: { endpoint: string; keys: { p256dh: string; auth: string } },
): Promise<PushSubscriptionSummary> {
  return fetchJson<PushSubscriptionSummary>("/api/push/subscriptions", {
    method: "POST",
    body: subscription,
    token,
  });
}

export async function deletePushSubscription(
  token: string,
  subscriptionId: string,
): Promise<void> {
  const encoded = encodeURIComponent(subscriptionId);
  await fetchJson<{ deleted: boolean }>(`/api/push/subscriptions/${encoded}`, {
    method: "DELETE",
    token,
  });
}

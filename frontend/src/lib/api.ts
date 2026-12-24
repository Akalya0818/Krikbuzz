import type {
  BallEvent,
  BallsReplayResponse,
  MatchDetailResponse,
  MatchesListResponse,
} from "../types/match";
import { clientEnv } from "./env";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function fetchJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const url = `${clientEnv.apiUrl}${path}`;
  const res = await fetch(url, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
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
    throw new ApiError(res.status, detail);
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

export async function fetchMatches(signal?: AbortSignal): Promise<MatchesListResponse> {
  const data = await fetchJson<MatchesListResponse>("/api/matches", signal);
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
  const data = await fetchJson<MatchDetailResponse>(`/api/matches/${encoded}`, signal);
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
    signal,
  );
  if (!data || !Array.isArray(data.balls)) {
    throw new ApiError(502, "Malformed replay balls payload.");
  }
  return data;
}

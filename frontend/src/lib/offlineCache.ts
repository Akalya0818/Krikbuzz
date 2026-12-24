import type { MatchDetailResponse } from "../types/match";

const STORAGE_KEY = "krikbuzz_offline_scorecards_v1";
const MAX_CACHED_MATCHES = 5;

export interface CachedMatchSnapshot {
  matchId: string;
  savedAt: string;
  data: MatchDetailResponse;
}

export interface CacheWriteResult {
  ok: boolean;
  reason?: "unavailable" | "quota_exceeded" | "invalid";
}

function readAll(): Record<string, CachedMatchSnapshot> {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed !== "object" || parsed === null) return {};
    return parsed as Record<string, CachedMatchSnapshot>;
  } catch {
    return {};
  }
}

export function saveOfflineMatchSnapshot(match: MatchDetailResponse): CacheWriteResult {
  if (typeof window === "undefined" || !match || typeof match.id !== "string") {
    return { ok: false, reason: "invalid" };
  }
  try {
    const all = readAll();
    const existing = all[match.id];
    // Never overwrite a newer persisted snapshot with a stale older sequence.
    if (existing && existing.data.lastSeq > match.lastSeq) {
      return { ok: true };
    }
    all[match.id] = {
      matchId: match.id,
      savedAt: new Date().toISOString(),
      data: {
        ...match,
        // Cap recent deliveries per innings to keep storage small and bounded.
        innings: match.innings.map((inn) => ({
          ...inn,
          currentOverDeliveries: inn.currentOverDeliveries.slice(-18),
        })),
      },
    };
    // Evict oldest snapshots beyond MAX_CACHED_MATCHES.
    const entries = Object.values(all).sort((a, b) => b.savedAt.localeCompare(a.savedAt));
    const trimmed: Record<string, CachedMatchSnapshot> = {};
    for (const entry of entries.slice(0, MAX_CACHED_MATCHES)) {
      trimmed[entry.matchId] = entry;
    }
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(trimmed));
    return { ok: true };
  } catch (err) {
    if (
      err instanceof DOMException &&
      (err.name === "QuotaExceededError" || err.code === 22)
    ) {
      return { ok: false, reason: "quota_exceeded" };
    }
    return { ok: false, reason: "unavailable" };
  }
}

export function loadOfflineMatchSnapshot(matchId: string): CachedMatchSnapshot | null {
  if (typeof window === "undefined") return null;
  const all = readAll();
  const entry = all[matchId];
  if (!entry || typeof entry.savedAt !== "string" || !entry.data || entry.data.id !== matchId) {
    return null;
  }
  return entry;
}

export function clearOfflineMatchSnapshots(): void {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Ignore storage removal errors.
  }
}

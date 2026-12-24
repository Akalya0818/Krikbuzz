import { useCallback, useEffect, useState } from "react";
import { PageContainer } from "../components/layout/PageContainer";
import { SectionHeading } from "../components/layout/SectionHeading";
import { LeaderboardTable } from "../components/leaderboard/LeaderboardTable";
import { Button } from "../components/ui/Button";
import { ApiError, fetchLeaderboard, fetchMatches } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { LeaderboardEntry } from "../types/engagement";
import type { AppRoute } from "../lib/router";
import type { MatchListItem } from "../types/match";

export interface LeaderboardPageProps {
  onNavigate: (route: AppRoute) => void;
}

export function LeaderboardPage({ onNavigate }: LeaderboardPageProps) {
  const { user } = useAuth();
  const [matches, setMatches] = useState<MatchListItem[]>([]);
  const [selectedMatchId, setSelectedMatchId] = useState<string>("demo");
  const [entries, setEntries] = useState<LeaderboardEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    void fetchMatches(controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        setMatches(res.matches);
        if (res.matches.length > 0 && !res.matches.some((m) => m.id === "demo")) {
          setSelectedMatchId(res.matches[0].id);
        }
      })
      .catch(() => {
        // Fallback to default matchId "demo" when listing fails.
      });
    return () => controller.abort();
  }, []);

  const loadLeaderboard = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchLeaderboard(selectedMatchId, signal);
        if (!signal?.aborted) {
          setEntries(res.entries);
        }
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        setEntries([]);
        setError(err instanceof ApiError ? err.message : "Failed to load leaderboard.");
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [selectedMatchId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadLeaderboard(controller.signal);
    return () => controller.abort();
  }, [loadLeaderboard, reloadTick]);

  return (
    <PageContainer className="flex flex-col gap-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <SectionHeading
          eyebrow="Fan Challenge"
          title="Leaderboard"
          description="Live over-runs prediction standings ranked by the backend with sequential tie-breaking."
        />
        <div className="flex flex-wrap items-center gap-2">
          {matches.length > 1 && (
            <label className="flex items-center gap-2 text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
              <span>Match</span>
              <select
                value={selectedMatchId}
                onChange={(e) => setSelectedMatchId(e.target.value)}
                className="min-h-9 rounded-[var(--kb-radius-sm)] border border-[var(--kb-border-strong)] bg-[var(--kb-surface)] px-2.5 text-[var(--kb-text-sm)] text-[var(--kb-text-primary)]"
              >
                {matches.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.title} ({m.id})
                  </option>
                ))}
              </select>
            </label>
          )}
          <Button
            variant="secondary"
            size="sm"
            onClick={() => onNavigate({ name: "match", matchId: selectedMatchId })}
          >
            Open Match Centre
          </Button>
        </div>
      </div>

      <LeaderboardTable
        entries={entries}
        currentUserId={user?.id ?? null}
        loading={loading}
        error={error}
        onRetry={() => setReloadTick((n) => n + 1)}
        title={`Standings · ${selectedMatchId}`}
        subtitle="Exact hit: 10 pts · Adjacent bucket: 3 pts · Miss: 0 pts"
      />
    </PageContainer>
  );
}

import { useCallback, useEffect, useState } from "react";
import { MatchStatusBadge, type MatchLifecycleStatus } from "../components/cricket/MatchStatusBadge";
import { OversDisplay } from "../components/cricket/OversDisplay";
import { ScoreTypography } from "../components/cricket/ScoreTypography";
import { TeamAvatar } from "../components/cricket/TeamAvatar";
import { PageContainer } from "../components/layout/PageContainer";
import { SectionHeading } from "../components/layout/SectionHeading";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { AlertIcon, ArrowRightIcon, MatchesIcon, RefreshIcon } from "../components/ui/Icons";
import { Skeleton } from "../components/ui/Skeleton";
import { fetchMatches, formatUserFacingError } from "../lib/api";
import type { AppRoute } from "../lib/router";
import type { MatchListItem } from "../types/match";

export interface MatchesPageProps {
  onNavigate: (route: AppRoute) => void;
}

function mapStatus(raw: string): MatchLifecycleStatus {
  const lower = raw.toLowerCase();
  if (lower === "live" || lower === "in_progress") return "live";
  if (lower === "completed" || lower === "finished") return "completed";
  return "upcoming";
}

export function MatchesPage({ onNavigate }: MatchesPageProps) {
  const [matches, setMatches] = useState<MatchListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const reload = useCallback(() => {
    setError(null);
    if (matches.length > 0) {
      setRefreshing(true);
    } else {
      setLoading(true);
    }
    setRefreshTick((n) => n + 1);
  }, [matches.length]);

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      try {
        const res = await fetchMatches(controller.signal);
        if (!controller.signal.aborted) {
          setMatches(res.matches);
          setError(null);
        }
      } catch (err) {
        if ((err as Error).name !== "AbortError" && !controller.signal.aborted) {
          setError(formatUserFacingError(err, "Failed to load matches."));
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    }

    void load();
    return () => controller.abort();
  }, [refreshTick]);

  return (
    <PageContainer className="flex flex-col gap-6">
      <SectionHeading
        eyebrow="Live Centre"
        title="Matches"
        description="Authoritative match listings streamed from FastAPI & PostgreSQL."
        action={
          <Button variant="secondary" size="sm" onClick={reload} disabled={loading || refreshing}>
            <RefreshIcon className={refreshing ? "h-4 w-4 animate-spin" : "h-4 w-4"} />
            {refreshing ? "Refreshing" : "Refresh"}
          </Button>
        }
      />

      {loading && matches.length === 0 && (
        <div role="status" aria-label="Loading matches" className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {[0, 1].map((idx) => (
            <Card key={idx} className="flex flex-col gap-4">
              <div className="flex items-center justify-between gap-2">
                <Skeleton className="h-6 w-24" />
                <Skeleton className="h-4 w-20" />
              </div>
              <Skeleton className="h-7 w-3/4" />
              <div className="flex items-center justify-between gap-4">
                <Skeleton className="h-8 w-36" />
                <Skeleton className="h-8 w-20" />
              </div>
              <div className="flex items-center justify-between border-t border-[var(--kb-border)] pt-4">
                <Skeleton className="h-4 w-24" />
                <Skeleton className="h-9 w-36" />
              </div>
            </Card>
          ))}
          <span className="sr-only">Loading matches...</span>
        </div>
      )}

      {!loading && error && matches.length === 0 && (
        <ErrorState
          title="Could not load matches"
          description={error}
          onRetry={reload}
          retryLabel="Retry"
        />
      )}

      {!loading && error && matches.length > 0 && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-[var(--kb-radius-sm)] border border-[var(--kb-error-border)] bg-[var(--kb-error-bg)] px-3.5 py-2.5 text-[var(--kb-text-xs)] text-[var(--kb-error)]"
        >
          <AlertIcon className="h-4 w-4 shrink-0 mt-0.5" />
          <span>Refresh failed ({error}). Showing last loaded match listings.</span>
        </div>
      )}

      {!loading && !error && matches.length === 0 && (
        <EmptyState
          icon={<MatchesIcon className="h-6 w-6" />}
          title="No matches available"
          description="The backend returned no active or historical matches yet."
        />
      )}

      {matches.length > 0 && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {matches.map((m) => (
            <Card key={m.id} variant="interactive" className="flex flex-col justify-between gap-5">
              <div className="flex flex-col gap-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <MatchStatusBadge status={mapStatus(m.status)} />
                    <Badge variant="completed" className="font-[var(--kb-font-mono)] tracking-normal">
                      {m.id}
                    </Badge>
                  </div>
                  <div className="flex items-center gap-2 text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
                    <span>{m.oversPerInnings} ov</span>
                    {m.cycle !== null && <span>· Cycle {m.cycle}</span>}
                  </div>
                </div>

                <div>
                  <h2 className="text-[var(--kb-text-h2)] font-bold text-[var(--kb-text-primary)]">
                    {m.title}
                  </h2>
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <TeamAvatar code={m.teamA.shortCode} tone="emerald" size="sm" />
                      <span className="text-[var(--kb-text-sm)] font-medium text-[var(--kb-text-secondary)]">
                        {m.teamA.shortCode}
                      </span>
                      <span className="text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">vs</span>
                      <TeamAvatar code={m.teamB.shortCode} tone="blue" size="sm" />
                      <span className="text-[var(--kb-text-sm)] font-medium text-[var(--kb-text-secondary)]">
                        {m.teamB.shortCode}
                      </span>
                    </div>

                    {m.scoreboard ? (
                      <div className="flex items-baseline gap-2.5">
                        <ScoreTypography
                          runs={m.scoreboard.runs}
                          wickets={m.scoreboard.wickets}
                          size="md"
                        />
                        <OversDisplay overs={m.scoreboard.overs} />
                      </div>
                    ) : (
                      <span className="text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
                        No scoreboard yet
                      </span>
                    )}
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between gap-3 border-t border-[var(--kb-border)] pt-4">
                <span className="kb-tabular font-[var(--kb-font-mono)] text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
                  {m.innings ? `Innings ${m.innings} · ` : ""}seq {m.lastSeq}
                </span>
                <Button
                  variant={m.id === "demo" ? "primary" : "secondary"}
                  size="sm"
                  onClick={() => onNavigate({ name: "match", matchId: m.id })}
                >
                  Open Match Centre
                  <ArrowRightIcon className="h-4 w-4" />
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}
    </PageContainer>
  );
}

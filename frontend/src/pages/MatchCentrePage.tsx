import { useCallback, useEffect, useRef, useState } from "react";
import { AICommentaryPanel } from "../components/ai/AICommentaryPanel";
import { AskTheMatchPanel } from "../components/ai/AskTheMatchPanel";
import { InningsSummaryPanel } from "../components/ai/InningsSummaryPanel";
import { ChatPanel } from "../components/chat/ChatPanel";
import { SectionHeading } from "../components/layout/SectionHeading";
import { PageContainer } from "../components/layout/PageContainer";
import { LeaderboardTable } from "../components/leaderboard/LeaderboardTable";
import { NotificationSettingsCard } from "../components/notifications/NotificationSettingsCard";
import { BattingScorecardTable } from "../components/match/BattingScorecardTable";
import { BowlingScorecardTable } from "../components/match/BowlingScorecardTable";
import { CurrentCreaseCard } from "../components/match/CurrentCreaseCard";
import { InningsSelector } from "../components/match/InningsSelector";
import { LiveScoreboard } from "../components/match/LiveScoreboard";
import { MatchHeader } from "../components/match/MatchHeader";
import { RecentBallTimeline } from "../components/match/RecentBallTimeline";
import { PredictionCard } from "../components/predictions/PredictionCard";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { AlertIcon, MatchesIcon, RefreshIcon } from "../components/ui/Icons";
import { Skeleton } from "../components/ui/Skeleton";
import { useMatchSocket } from "../hooks/useMatchSocket";
import { useOnlineStatus } from "../hooks/useOnlineStatus";
import { ApiError, fetchLeaderboard, fetchMatchDetail, formatUserFacingError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { loadOfflineMatchSnapshot, saveOfflineMatchSnapshot } from "../lib/offlineCache";
import type { AppRoute } from "../lib/router";
import type { CommentaryWsEvent } from "../types/ai";
import type { ChatMessageItem, LeaderboardEntry } from "../types/engagement";
import type { BallEvent, MatchDetailResponse } from "../types/match";

export interface MatchCentrePageProps {
  matchId: string;
  onNavigate: (route: AppRoute) => void;
  onOpenAuth?: () => void;
}

const MAX_RECENT_BALLS = 18;
const MAX_WS_CHAT_BUFFER = 100;
const MAX_WS_COMMENTARY_BUFFER = 100;

export function MatchCentrePage({ matchId, onNavigate, onOpenAuth }: MatchCentrePageProps) {
  const { user } = useAuth();
  const isOnline = useOnlineStatus();
  const [match, setMatch] = useState<MatchDetailResponse | null>(null);
  const [cachedAt, setCachedAt] = useState<string | null>(null);
  const [isOfflineSnapshot, setIsOfflineSnapshot] = useState(false);
  const [loading, setLoading] = useState(true);
  const [errorStatus, setErrorStatus] = useState<number | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [selectedInningsNo, setSelectedInningsNo] = useState<number | null>(null);
  const [recentBalls, setRecentBalls] = useState<BallEvent[]>([]);
  const [reloadTick, setReloadTick] = useState(0);

  // Fan engagement state (M16) — updated via the single shared MatchCentre WebSocket.
  const [incomingChat, setIncomingChat] = useState<ChatMessageItem[]>([]);
  const [incomingCommentary, setIncomingCommentary] = useState<CommentaryWsEvent[]>([]);
  const [predictionRefreshTick, setPredictionRefreshTick] = useState(0);
  const [leaderboardEntries, setLeaderboardEntries] = useState<LeaderboardEntry[]>([]);
  const [leaderboardLoading, setLeaderboardLoading] = useState(true);
  const [leaderboardError, setLeaderboardError] = useState<string | null>(null);

  const refreshingRef = useRef(false);
  const mountedRef = useRef(true);
  const noopAuth = useCallback(() => {}, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadSnapshot = useCallback(
    async (opts?: { silent?: boolean; signal?: AbortSignal }): Promise<number | null> => {
      if (opts?.silent && refreshingRef.current) return null;
      refreshingRef.current = true;
      if (!opts?.silent) {
        setLoading(true);
        setErrorMessage(null);
        setErrorStatus(null);
      }
      try {
        const data = await fetchMatchDetail(matchId, opts?.signal);
        if (!mountedRef.current || opts?.signal?.aborted) return null;
        setMatch(data);
        setCachedAt(null);
        setIsOfflineSnapshot(false);
        saveOfflineMatchSnapshot(data);
        setErrorMessage(null);
        setErrorStatus(null);

        // Pick active innings on first load or if previously selected innings disappeared.
        setSelectedInningsNo((prev) => {
          if (prev !== null && data.innings.some((i) => i.inningsNo === prev)) {
            // Auto-follow live transition only if user was already watching the previous live innings.
            return prev;
          }
          return data.activeInningsNo ?? data.innings[data.innings.length - 1]?.inningsNo ?? null;
        });

        // Seed recent balls from active innings's currentOverDeliveries when empty.
        const activeInn =
          data.innings.find((i) => i.inningsNo === data.activeInningsNo) ??
          data.innings[data.innings.length - 1];
        if (activeInn && activeInn.currentOverDeliveries.length > 0) {
          setRecentBalls((prev) => {
            if (prev.length === 0) return activeInn.currentOverDeliveries.slice(-MAX_RECENT_BALLS);
            const seen = new Set(prev.map((b) => b.seq));
            const merged = [...prev];
            for (const b of activeInn.currentOverDeliveries) {
              if (!seen.has(b.seq)) {
                merged.push(b);
                seen.add(b.seq);
              }
            }
            return merged.sort((a, b) => a.seq - b.seq).slice(-MAX_RECENT_BALLS);
          });
        }
        return data.lastSeq;
      } catch (err) {
        if ((err as Error).name === "AbortError") return null;
        if (!mountedRef.current) return null;
        if (!opts?.silent) {
          if (err instanceof ApiError && err.status === 404) {
            setErrorStatus(404);
            setErrorMessage(formatUserFacingError(err));
          } else {
            // Fall back honestly to last-known public snapshot when network/backend is unreachable.
            const cached = loadOfflineMatchSnapshot(matchId);
            if (cached) {
              setMatch(cached.data);
              setCachedAt(cached.savedAt);
              setIsOfflineSnapshot(true);
              setSelectedInningsNo(
                cached.data.activeInningsNo ??
                  cached.data.innings[cached.data.innings.length - 1]?.inningsNo ??
                  null,
              );
              setErrorStatus(null);
              setErrorMessage(null);
            } else {
              setErrorStatus(err instanceof ApiError ? err.status : null);
              setErrorMessage(
                !navigator.onLine
                  ? "No offline scorecard is cached for this match yet. Load it while online first to view it offline."
                  : formatUserFacingError(err, "Failed to load match."),
              );
            }
          }
        }
        return null;
      } finally {
        refreshingRef.current = false;
        if (mountedRef.current && !opts?.silent && !opts?.signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [matchId],
  );

  useEffect(() => {
    setIncomingChat([]);
    setIncomingCommentary([]);
    setRecentBalls([]);
    setIsOfflineSnapshot(false);
    setCachedAt(null);
    const controller = new AbortController();
    void loadSnapshot({ silent: false, signal: controller.signal });
    return () => controller.abort();
  }, [loadSnapshot, matchId, reloadTick]);

  // Automatically revalidate authoritative snapshot when browser connectivity returns.
  useEffect(() => {
    if (isOnline && isOfflineSnapshot) {
      void loadSnapshot({ silent: false });
    }
  }, [isOnline, isOfflineSnapshot, loadSnapshot]);

  const handleBallEvent = useCallback(
    (ball: BallEvent) => {
      setRecentBalls((prev) => {
        if (prev.some((b) => b.seq === ball.seq)) return prev;
        return [...prev, ball].sort((a, b) => a.seq - b.seq).slice(-MAX_RECENT_BALLS);
      });

      // Immediately reflect authoritative post-ball scoreboard snapshot for live innings.
      setMatch((prev) => {
        if (!prev) return prev;
        if (ball.transition !== null || ball.cycleResult !== null || ball.cycle !== prev.cycle) {
          return { ...prev, lastSeq: Math.max(prev.lastSeq, ball.seq) };
        }
        return {
          ...prev,
          lastSeq: Math.max(prev.lastSeq, ball.seq),
          innings: prev.innings.map((inn) =>
            inn.inningsNo === ball.innings
              ? {
                  ...inn,
                  totalRuns: ball.scoreboard.runs,
                  wickets: ball.scoreboard.wickets,
                  legalDeliveries: ball.scoreboard.legalDeliveries,
                  overs: ball.scoreboard.overs,
                  runRate: ball.scoreboard.runRate,
                  target: ball.scoreboard.target,
                }
              : inn,
          ),
        };
      });

      // Refresh authoritative scorecards/striker/bowler/transitions silently from backend.
      void loadSnapshot({ silent: true });
    },
    [loadSnapshot],
  );

  const loadLeaderboard = useCallback(
    async (opts?: { silent?: boolean; signal?: AbortSignal }) => {
      if (!opts?.silent) {
        setLeaderboardLoading(true);
        setLeaderboardError(null);
      }
      try {
        const res = await fetchLeaderboard(matchId, opts?.signal);
        if (!mountedRef.current || opts?.signal?.aborted) return;
        setLeaderboardEntries(res.entries);
        setLeaderboardError(null);
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        if (!mountedRef.current || opts?.silent) return;
        setLeaderboardError(err instanceof ApiError ? err.message : "Failed to load leaderboard.");
      } finally {
        if (mountedRef.current && !opts?.silent && !opts?.signal?.aborted) {
          setLeaderboardLoading(false);
        }
      }
    },
    [matchId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadLeaderboard({ silent: false, signal: controller.signal });
    return () => controller.abort();
  }, [loadLeaderboard]);

  const handleGapDetected = useCallback(async (): Promise<number | null> => {
    return await loadSnapshot({ silent: true });
  }, [loadSnapshot]);

  const handleChatMessage = useCallback((msg: ChatMessageItem) => {
    setIncomingChat((prev) => {
      if (prev.some((m) => m.id === msg.id)) return prev;
      return [...prev, msg].slice(-MAX_WS_CHAT_BUFFER);
    });
  }, []);

  const handleCommentaryEvent = useCallback((ev: CommentaryWsEvent) => {
    setIncomingCommentary((prev) => {
      const idx = prev.findIndex((item) => item.seq === ev.seq);
      if (idx !== -1) {
        const existing = prev[idx];
        if (existing.source === "ai" && ev.source !== "ai") return prev;
        if (existing.source === ev.source && existing.text === ev.text) return prev;
        const copy = [...prev];
        copy[idx] = ev;
        return copy;
      }
      return [...prev, ev].slice(-MAX_WS_COMMENTARY_BUFFER);
    });
  }, []);

  const handlePredictionSettled = useCallback(() => {
    setPredictionRefreshTick((n) => n + 1);
  }, []);

  const handleLeaderboardEvent = useCallback(() => {
    // Re-fetch authoritative standings from the backend rather than ranking client-side.
    void loadLeaderboard({ silent: true });
  }, [loadLeaderboard]);

  const { connectionState, lastSeq, reconnectNow } = useMatchSocket({
    matchId,
    initialSeq: match?.lastSeq ?? null,
    enabled: match !== null && errorStatus !== 404 && isOnline && !isOfflineSnapshot,
    onBallEvent: handleBallEvent,
    onGapDetected: handleGapDetected,
    onChatMessage: handleChatMessage,
    onCommentaryEvent: handleCommentaryEvent,
    onPredictionSettled: handlePredictionSettled,
    onLeaderboardEvent: handleLeaderboardEvent,
  });

  if (loading) {
    return (
      <PageContainer>
        <div
          role="status"
          aria-label={`Loading match ${matchId}`}
          className="flex flex-col gap-6"
        >
          <Card className="flex flex-col gap-4 p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Skeleton className="h-7 w-40" />
              <Skeleton className="h-6 w-28" />
            </div>
            <Skeleton className="h-9 w-2/3" />
            <div className="flex items-center gap-3">
              <Skeleton className="h-8 w-36" />
              <Skeleton className="h-8 w-36" />
            </div>
          </Card>
          <Card className="flex flex-col gap-4 p-5 sm:p-6">
            <Skeleton className="h-5 w-32" />
            <Skeleton className="h-12 w-48" />
            <div className="flex flex-wrap gap-2">
              <Skeleton className="h-8 w-24" />
              <Skeleton className="h-8 w-24" />
              <Skeleton className="h-8 w-24" />
            </div>
          </Card>
          <span className="sr-only">Loading match &ldquo;{matchId}&rdquo;...</span>
        </div>
      </PageContainer>
    );
  }

  if (errorStatus === 404) {
    return (
      <PageContainer size="narrow">
        <EmptyState
          icon={<MatchesIcon className="h-6 w-6" />}
          title="Match not found"
          description={`No match exists with ID "${matchId}".`}
          action={
            <Button variant="primary" onClick={() => onNavigate({ name: "matches" })}>
              Browse Matches
            </Button>
          }
        />
      </PageContainer>
    );
  }

  if (errorMessage || !match) {
    return (
      <PageContainer size="narrow">
        <ErrorState
          title="Unable to load match"
          description={errorMessage ?? "Unexpected error loading match data."}
          onRetry={() => setReloadTick((n) => n + 1)}
          retryLabel="Retry"
        />
      </PageContainer>
    );
  }

  const displayedInnings =
    match.innings.find((i) => i.inningsNo === selectedInningsNo) ??
    match.innings.find((i) => i.inningsNo === match.activeInningsNo) ??
    match.innings[match.innings.length - 1] ??
    null;

  const isViewingLiveInnings =
    displayedInnings !== null &&
    displayedInnings.inningsNo === match.activeInningsNo &&
    displayedInnings.status === "in_progress";

  const timelineDeliveries = isViewingLiveInnings
    ? recentBalls.filter((b) => b.innings === displayedInnings.inningsNo && b.cycle === match.cycle)
    : (displayedInnings?.currentOverDeliveries ?? []);

  return (
    <PageContainer className="flex flex-col gap-6">
      {isOfflineSnapshot && (
        <div
          role="status"
          aria-live="polite"
          className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--kb-radius-sm)] border border-[var(--kb-warning-border)] bg-[var(--kb-warning-bg)] px-4 py-3 text-[var(--kb-text-xs)] text-[var(--kb-warning)]"
        >
          <div className="flex items-start gap-2">
            <AlertIcon className="h-4 w-4 shrink-0 mt-0.5" />
            <span>
              <strong>Offline snapshot (stale — not live).</strong>{" "}
              Showing last-known scorecard
              {cachedAt ? ` · Last synced ${new Date(cachedAt).toLocaleString()}` : ""}.
            </span>
          </div>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setReloadTick((n) => n + 1)}
          >
            <RefreshIcon className="h-3.5 w-3.5" />
            Retry Live Sync
          </Button>
        </div>
      )}

      <MatchHeader
        match={match}
        connectionState={isOfflineSnapshot || !isOnline ? "disconnected" : connectionState}
        lastSeq={Math.max(match.lastSeq, lastSeq)}
        onBack={() => onNavigate({ name: "matches" })}
        onReconnect={reconnectNow}
      />

      {match.innings.length === 0 ? (
        <EmptyState
          icon={<MatchesIcon className="h-6 w-6" />}
          title="No innings data yet"
          description="This match has not started an innings yet. Data will appear automatically once deliveries are recorded."
        />
      ) : (
        <>
          <InningsSelector
            innings={match.innings}
            selectedInningsNo={displayedInnings?.inningsNo ?? 1}
            onSelect={setSelectedInningsNo}
          />

          {displayedInnings && (
            <>
              <LiveScoreboard
                innings={displayedInnings}
                oversPerInnings={match.oversPerInnings}
                isLiveView={isViewingLiveInnings}
              />

              <RecentBallTimeline
                deliveries={timelineDeliveries}
                title={isViewingLiveInnings ? "Recent Balls" : "Final Over Deliveries"}
              />

              {isViewingLiveInnings && <CurrentCreaseCard innings={displayedInnings} />}

              <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
                <div className="xl:col-span-7">
                  <BattingScorecardTable
                    rows={displayedInnings.battingScorecard}
                    strikerId={displayedInnings.strikerId}
                    inningsStatus={displayedInnings.status}
                  />
                </div>
                <div className="xl:col-span-5">
                  <BowlingScorecardTable rows={displayedInnings.bowlingScorecard} />
                </div>
              </div>
            </>
          )}
        </>
      )}

      <section aria-label="AI match insights" className="flex flex-col gap-5 pt-2">
        <SectionHeading
          eyebrow="Grounded AI"
          title="AI Commentary, Ask the Match & Innings Summary"
          description="Fact-checked commentary, evidence-backed Q&A, and 3-highlight innings recaps."
        />

        <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
          <div className="xl:col-span-6">
            <AICommentaryPanel matchId={match.id} incomingEvents={incomingCommentary} />
          </div>
          <div className="flex flex-col gap-6 xl:col-span-6">
            <AskTheMatchPanel matchId={match.id} />
            <InningsSummaryPanel
              matchId={match.id}
              cycle={match.cycle}
              innings={match.innings}
            />
          </div>
        </div>
      </section>

      <section aria-label="Fan engagement" className="flex flex-col gap-5 pt-2">
        <SectionHeading
          eyebrow="Fan Engagement"
          title="Predictions, Leaderboard & Live Chat"
          description="Predict upcoming overs, track backend-ranked standings, and chat with moderated fans."
        />

        <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
          <div className="flex flex-col gap-6 xl:col-span-7">
            <PredictionCard
              match={match}
              refreshTrigger={predictionRefreshTick}
              onOpenAuth={onOpenAuth ?? noopAuth}
            />
            <LeaderboardTable
              entries={leaderboardEntries}
              currentUserId={user?.id ?? null}
              loading={leaderboardLoading}
              error={leaderboardError}
              onRetry={() => void loadLeaderboard({ silent: false })}
            />
          </div>
          <div className="xl:col-span-5">
            <ChatPanel
              matchId={match.id}
              incomingMessages={incomingChat}
              onOpenAuth={onOpenAuth ?? noopAuth}
            />
          </div>
        </div>

        <NotificationSettingsCard matchId={match.id} onOpenAuth={onOpenAuth ?? noopAuth} />
      </section>
    </PageContainer>
  );
}

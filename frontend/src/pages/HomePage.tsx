import { useEffect, useState } from "react";
import { LiveStatusIndicator } from "../components/cricket/LiveStatusIndicator";
import { OversDisplay } from "../components/cricket/OversDisplay";
import { ScoreTypography } from "../components/cricket/ScoreTypography";
import { StatPill } from "../components/cricket/StatPill";
import { TeamAvatar } from "../components/cricket/TeamAvatar";
import { PageContainer } from "../components/layout/PageContainer";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { ErrorState } from "../components/ui/ErrorState";
import {
  ArrowRightIcon,
  CheckCircleIcon,
  SignalIcon,
  TrophyIcon,
} from "../components/ui/Icons";
import { Skeleton } from "../components/ui/Skeleton";
import { fetchMatches } from "../lib/api";
import type { AppRoute } from "../lib/router";
import type { MatchListItem } from "../types/match";

export type HealthState =
  | { status: "checking" }
  | { status: "ok" }
  | { status: "error"; message: string };

export interface HomePageProps {
  health: HealthState;
  onRetryHealth: () => void;
  onNavigate: (route: AppRoute) => void;
}

const FEATURES: ReadonlyArray<{
  icon: "signal" | "trophy" | "check";
  title: string;
  description: string;
  accent: string;
}> = [
  {
    icon: "signal",
    title: "Ball-by-Ball Live",
    description:
      "Instant scorecards, over timelines, and seamless catch-up the moment you reconnect.",
    accent: "text-[var(--kb-accent-primary)] bg-[var(--kb-accent-primary-muted)]",
  },
  {
    icon: "trophy",
    title: "Predictions & Fan Chat",
    description:
      "Call the next over's runs, earn points on the live leaderboard, and react safely with fans.",
    accent: "text-[var(--kb-accent-secondary)] bg-[var(--kb-accent-secondary-muted)]",
  },
  {
    icon: "check",
    title: "Grounded AI Insights",
    description:
      "Every commentary line, innings recap, and Q&A answer is backed by verified match stats.",
    accent: "text-[var(--kb-warning)] bg-[var(--kb-warning-bg)]",
  },
];

export function HomePage({ health, onRetryHealth, onNavigate }: HomePageProps) {
  const [featuredMatch, setFeaturedMatch] = useState<MatchListItem | null>(null);
  const [loadingMatch, setLoadingMatch] = useState(true);

  useEffect(() => {
    if (health.status !== "ok") {
      setLoadingMatch(false);
      return;
    }
    const controller = new AbortController();
    setLoadingMatch(true);
    void fetchMatches(controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return;
        const preferred = res.matches.find((m) => m.id === "demo") ?? res.matches[0] ?? null;
        setFeaturedMatch(preferred);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFeaturedMatch(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingMatch(false);
      });
    return () => controller.abort();
  }, [health.status]);

  return (
    <PageContainer className="flex flex-col gap-10">
      <section className="relative overflow-hidden rounded-[var(--kb-radius-lg)] border border-[var(--kb-border)] bg-[var(--kb-surface)] p-6 sm:p-8 lg:p-12 shadow-[var(--kb-shadow-md)]">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -right-24 -top-24 h-80 w-80 rounded-full bg-[var(--kb-accent-primary)]/12 blur-3xl"
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -bottom-24 left-12 h-72 w-72 rounded-full bg-[var(--kb-accent-secondary)]/10 blur-3xl"
        />

        <div className="relative grid grid-cols-1 items-center gap-8 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <div className="inline-flex items-center gap-2 rounded-full border border-[var(--kb-live)]/35 bg-[var(--kb-live-bg)] px-3 py-1">
              <LiveStatusIndicator label="Live Match Centre" />
            </div>

            <h1 className="mt-5 text-[2rem] sm:text-[2.5rem] lg:text-[3rem] font-extrabold leading-[1.06] tracking-tight text-[var(--kb-text-primary)]">
              Every ball. Every prediction.{" "}
              <span className="text-[var(--kb-accent-primary)]">Live.</span>
            </h1>

            <p className="mt-4 max-w-xl text-[var(--kb-text-body)] leading-relaxed text-[var(--kb-text-secondary)]">
              Follow real-time cricket scores, call the next over, chat with fans, and ask
              verified AI questions — built for fast, effortless matchday viewing.
            </p>

            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Button
                variant="primary"
                size="lg"
                onClick={() =>
                  onNavigate({ name: "match", matchId: featuredMatch?.id ?? "demo" })
                }
              >
                Watch Live Match
                <ArrowRightIcon className="h-4 w-4" />
              </Button>
              <Button variant="outline" size="lg" onClick={() => onNavigate({ name: "matches" })}>
                Browse Matches
              </Button>
            </div>
          </div>

          <div className="lg:col-span-5">
            <div className="rounded-[var(--kb-radius-md)] border border-[var(--kb-border-strong)] bg-[var(--kb-bg-primary)]/75 p-5 backdrop-blur-sm shadow-[var(--kb-shadow-sm)]">
              {loadingMatch ? (
                <div className="flex flex-col gap-4" role="status" aria-label="Loading live match">
                  <Skeleton className="h-5 w-28" />
                  <Skeleton className="h-7 w-full" />
                  <Skeleton className="h-12 w-40" />
                  <div className="grid grid-cols-3 gap-2">
                    <Skeleton className="h-12 w-full" />
                    <Skeleton className="h-12 w-full" />
                    <Skeleton className="h-12 w-full" />
                  </div>
                </div>
              ) : featuredMatch ? (
                <div className="flex flex-col gap-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <LiveStatusIndicator label="On Air Now" />
                    <span className="kb-tabular whitespace-nowrap text-[var(--kb-text-xs)] font-medium text-[var(--kb-text-muted)]">
                      {featuredMatch.oversPerInnings} ov match
                      {featuredMatch.innings ? ` · Inn ${featuredMatch.innings}` : ""}
                    </span>
                  </div>

                  <div>
                    <p className="text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)]">
                      {featuredMatch.title}
                    </p>
                    <div className="mt-3 flex items-center gap-2.5">
                      <TeamAvatar code={featuredMatch.teamA.shortCode} tone="emerald" size="sm" />
                      <span className="text-[var(--kb-text-xs)] font-semibold text-[var(--kb-text-secondary)]">
                        {featuredMatch.teamA.shortCode}
                      </span>
                      <span className="text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">vs</span>
                      <TeamAvatar code={featuredMatch.teamB.shortCode} tone="blue" size="sm" />
                      <span className="text-[var(--kb-text-xs)] font-semibold text-[var(--kb-text-secondary)]">
                        {featuredMatch.teamB.shortCode}
                      </span>
                    </div>
                  </div>

                  {featuredMatch.scoreboard ? (
                    <>
                      <div className="flex items-baseline justify-between gap-3 border-t border-[var(--kb-border)] pt-4">
                        <div className="flex items-baseline gap-2.5">
                          <ScoreTypography
                            runs={featuredMatch.scoreboard.runs}
                            wickets={featuredMatch.scoreboard.wickets}
                            size="lg"
                          />
                          <OversDisplay overs={featuredMatch.scoreboard.overs} />
                        </div>
                        {featuredMatch.battingTeam && (
                          <span className="rounded-full bg-[var(--kb-surface-elevated)] px-2.5 py-0.5 text-[var(--kb-text-xs)] font-semibold text-[var(--kb-text-secondary)]">
                            {featuredMatch.battingTeam} batting
                          </span>
                        )}
                      </div>

                      <div className="grid grid-cols-3 gap-2">
                        <StatPill
                          label="CRR"
                          value={featuredMatch.scoreboard.runRate.toFixed(2)}
                        />
                        <StatPill
                          label="Target"
                          value={featuredMatch.scoreboard.target ?? "—"}
                        />
                        <StatPill
                          label="Overs"
                          value={`${featuredMatch.oversPerInnings}.0`}
                        />
                      </div>
                    </>
                  ) : (
                    <p className="border-t border-[var(--kb-border)] pt-3 text-[var(--kb-text-sm)] text-[var(--kb-text-muted)]">
                      Match centre is open and waiting for the first ball.
                    </p>
                  )}

                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => onNavigate({ name: "match", matchId: featuredMatch.id })}
                    className="w-full justify-center"
                  >
                    Open Full Scorecard
                    <ArrowRightIcon className="h-4 w-4" />
                  </Button>
                </div>
              ) : (
                <div className="flex flex-col items-start gap-3 py-4">
                  <p className="text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)]">
                    Always-live match centre
                  </p>
                  <p className="text-[var(--kb-text-xs)] leading-relaxed text-[var(--kb-text-muted)]">
                    Open the live scoreboard to track every delivery, batting card, and over
                    prediction in real time.
                  </p>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => onNavigate({ name: "match", matchId: "demo" })}
                  >
                    Open Match Centre
                    <ArrowRightIcon className="h-4 w-4" />
                  </Button>
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {health.status === "error" && (
        <ErrorState
          title="Connection unavailable"
          description="Live scores could not be reached right now. Please check your connection and try again."
          onRetry={onRetryHealth}
          retryLabel="Retry connection"
        />
      )}

      <section aria-label="Highlights" className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {FEATURES.map((feat) => (
          <Card
            key={feat.title}
            variant="elevated"
            className="flex flex-col gap-3 border-[var(--kb-border)] transition-colors duration-[var(--kb-transition-fast)] hover:border-[var(--kb-border-strong)]"
          >
            <div className={`inline-flex h-10 w-10 items-center justify-center rounded-[var(--kb-radius-sm)] ${feat.accent}`}>
              {feat.icon === "signal" && <SignalIcon className="h-5 w-5" />}
              {feat.icon === "trophy" && <TrophyIcon className="h-5 w-5" />}
              {feat.icon === "check" && <CheckCircleIcon className="h-5 w-5" />}
            </div>
            <h2 className="text-[var(--kb-text-h2)] font-semibold text-[var(--kb-text-primary)]">
              {feat.title}
            </h2>
            <p className="text-[var(--kb-text-sm)] leading-relaxed text-[var(--kb-text-secondary)]">
              {feat.description}
            </p>
          </Card>
        ))}
      </section>
    </PageContainer>
  );
}

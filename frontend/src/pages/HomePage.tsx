import { LiveStatusIndicator } from "../components/cricket/LiveStatusIndicator";
import { MatchStatusBadge } from "../components/cricket/MatchStatusBadge";
import { OversDisplay } from "../components/cricket/OversDisplay";
import { ScoreTypography } from "../components/cricket/ScoreTypography";
import { StatPill } from "../components/cricket/StatPill";
import { TeamAvatar } from "../components/cricket/TeamAvatar";
import { PageContainer } from "../components/layout/PageContainer";
import { SectionHeading } from "../components/layout/SectionHeading";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { ErrorState } from "../components/ui/ErrorState";
import { ArrowRightIcon, CheckCircleIcon, ClockIcon } from "../components/ui/Icons";
import { LoadingIndicator } from "../components/ui/LoadingIndicator";
import { clientEnv } from "../lib/env";
import type { AppRoute } from "../lib/router";

export type HealthState =
  | { status: "checking" }
  | { status: "ok" }
  | { status: "error"; message: string };

export interface HomePageProps {
  health: HealthState;
  onRetryHealth: () => void;
  onNavigate: (route: AppRoute) => void;
}

export function HomePage({ health, onRetryHealth, onNavigate }: HomePageProps) {
  return (
    <PageContainer className="flex flex-col gap-10">
      <section className="rounded-[var(--kb-radius-lg)] border border-[var(--kb-border)] bg-[var(--kb-surface)] p-6 sm:p-8 lg:p-10 shadow-[var(--kb-shadow-md)]">
        <div className="max-w-2xl">
          <Badge variant="upcoming" icon={<ClockIcon className="h-3.5 w-3.5" />}>
            Module 15 · Live Match Centre
          </Badge>
          <h1 className="mt-4 text-[var(--kb-text-display)] font-bold leading-[1.1] text-[var(--kb-text-primary)]">
            Live cricket, engineered for every ball.
          </h1>
          <p className="mt-4 text-[var(--kb-text-body)] leading-relaxed text-[var(--kb-text-secondary)]">
            Krikbuzz Live pairs a deterministic scoring engine and race-free WebSocket replay with
            grounded AI commentary, predictions, and moderated fan chat.
          </p>
          <div className="mt-6 flex flex-wrap items-center gap-3">
            <Button variant="primary" size="lg" onClick={() => onNavigate({ name: "match", matchId: "demo" })}>
              Open Live Demo Match
              <ArrowRightIcon className="h-4 w-4" />
            </Button>
            <Button variant="outline" size="lg" onClick={() => onNavigate({ name: "matches" })}>
              Browse Matches
            </Button>
          </div>
        </div>
      </section>

      <section aria-labelledby="system-status-heading" className="flex flex-col gap-4">
        <SectionHeading
          eyebrow="Backend Connection"
          title="System Status"
          description="Real-time health probe against the configured FastAPI backend."
        />
        <Card className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <p className="text-[var(--kb-text-xs)] font-medium uppercase tracking-wider text-[var(--kb-text-muted)]">
              API Endpoint
            </p>
            <p className="mt-1 font-[var(--kb-font-mono)] text-[var(--kb-text-sm)] text-[var(--kb-text-secondary)] break-all">
              {clientEnv.apiUrl}
            </p>
          </div>
          <div className="shrink-0">
            {health.status === "checking" && <LoadingIndicator size="sm" label="Checking API..." />}
            {health.status === "ok" && (
              <Badge variant="success" icon={<CheckCircleIcon className="h-3.5 w-3.5" />}>
                API ok
              </Badge>
            )}
            {health.status === "error" && (
              <span className="sr-only">Backend unavailable</span>
            )}
          </div>
        </Card>
        {health.status === "error" && (
          <ErrorState
            title="Backend unavailable"
            description={`Could not reach /api/health (${health.message}).`}
            onRetry={onRetryHealth}
            retryLabel="Retry health check"
          />
        )}
      </section>

      <section aria-labelledby="primitives-heading" className="flex flex-col gap-4">
        <SectionHeading
          eyebrow="Component Foundation"
          title="Cricket UI Primitives"
          description="Structural typography and status primitives ready for Module 15 — placeholder dashes shown, no fabricated match data."
        />
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          <Card className="flex flex-col gap-4">
            <div className="flex items-center justify-between gap-2">
              <LiveStatusIndicator label="Indicator" />
              <MatchStatusBadge status="upcoming" />
            </div>
            <div className="flex items-center gap-3">
              <TeamAvatar code="TMA" tone="emerald" size="md" />
              <div className="min-w-0">
                <p className="text-[var(--kb-text-sm)] font-semibold text-[var(--kb-text-primary)] truncate">
                  Team Slot A
                </p>
                <OversDisplay overs="--.-" />
              </div>
              <ScoreTypography runs="--" wickets="-" size="md" className="ml-auto" />
            </div>
          </Card>

          <Card variant="elevated" className="flex flex-col justify-between gap-4">
            <p className="text-[var(--kb-text-xs)] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
              Status Variants
            </p>
            <div className="flex flex-wrap gap-2">
              <MatchStatusBadge status="live" />
              <MatchStatusBadge status="upcoming" />
              <MatchStatusBadge status="completed" />
              <Badge variant="success">Approved</Badge>
              <Badge variant="warning">Pending</Badge>
              <Badge variant="error">Alert</Badge>
            </div>
          </Card>

          <Card className="flex flex-col justify-between gap-4 md:col-span-2 lg:col-span-1">
            <p className="text-[var(--kb-text-xs)] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
              Compact Metric Slots
            </p>
            <div className="grid grid-cols-3 gap-2">
              <StatPill label="CRR" value="--.--" />
              <StatPill label="RRR" value="--.--" />
              <StatPill label="TGT" value="---" />
            </div>
          </Card>
        </div>
      </section>
    </PageContainer>
  );
}

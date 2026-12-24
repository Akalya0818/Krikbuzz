import { MatchStatusBadge, type MatchLifecycleStatus } from "../cricket/MatchStatusBadge";
import { TeamAvatar } from "../cricket/TeamAvatar";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { ArrowRightIcon, RefreshIcon } from "../ui/Icons";
import type { MatchDetailResponse, WsConnectionState } from "../../types/match";
import { ConnectionStatusBadge } from "./ConnectionStatusBadge";

export interface MatchHeaderProps {
  match: MatchDetailResponse;
  connectionState: WsConnectionState;
  lastSeq: number;
  onBack: () => void;
  onReconnect: () => void;
}

function mapMatchStatus(raw: string): MatchLifecycleStatus {
  const lower = raw.toLowerCase();
  if (lower === "live" || lower === "in_progress") return "live";
  if (lower === "completed" || lower === "finished") return "completed";
  return "upcoming";
}

export function MatchHeader({
  match,
  connectionState,
  lastSeq,
  onBack,
  onReconnect,
}: MatchHeaderProps) {
  const lifecycle = mapMatchStatus(match.status);
  const showReconnect =
    connectionState === "disconnected" || connectionState === "reconnecting";

  return (
    <Card className="flex flex-col gap-5 p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="ghost" size="sm" onClick={onBack} className="-ml-2">
            <ArrowRightIcon className="h-4 w-4 rotate-180" />
            All Matches
          </Button>
          <MatchStatusBadge status={lifecycle} />
          <ConnectionStatusBadge state={connectionState} />
        </div>

        <div className="flex items-center gap-2">
          <Badge variant="completed" className="font-[var(--kb-font-mono)] tracking-normal">
            {match.oversPerInnings} ov match
          </Badge>
          {match.cycle !== null && (
            <Badge variant="upcoming" className="font-[var(--kb-font-mono)] tracking-normal">
              Cycle {match.cycle}
            </Badge>
          )}
          <span
            aria-label={`Last sequence ${lastSeq}`}
            className="kb-tabular font-[var(--kb-font-mono)] text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]"
          >
            seq {lastSeq}
          </span>
          {showReconnect && (
            <Button variant="secondary" size="sm" onClick={onReconnect}>
              <RefreshIcon className="h-3.5 w-3.5" />
              Reconnect
            </Button>
          )}
        </div>
      </div>

      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <h1 className="text-[var(--kb-text-h1)] font-bold text-[var(--kb-text-primary)]">
            {match.title}
          </h1>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-2 text-[var(--kb-text-sm)] font-medium text-[var(--kb-text-secondary)]">
              <TeamAvatar code={match.teamA.shortCode} tone="emerald" size="sm" />
              <span>{match.teamA.name}</span>
            </span>
            <span className="text-[var(--kb-text-xs)] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
              vs
            </span>
            <span className="inline-flex items-center gap-2 text-[var(--kb-text-sm)] font-medium text-[var(--kb-text-secondary)]">
              <TeamAvatar code={match.teamB.shortCode} tone="blue" size="sm" />
              <span>{match.teamB.name}</span>
            </span>
          </div>
        </div>

        {match.latestCompletedCycle?.resultSummary && (
          <div className="rounded-[var(--kb-radius-sm)] border border-[var(--kb-border-strong)] bg-[var(--kb-bg-secondary)] px-3.5 py-2.5 sm:text-right">
            <p className="text-[0.6875rem] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
              Previous Cycle (#{match.latestCompletedCycle.cycle})
            </p>
            <p className="mt-0.5 text-[var(--kb-text-sm)] font-medium text-[var(--kb-text-primary)]">
              {match.latestCompletedCycle.resultSummary}
            </p>
          </div>
        )}
      </div>
    </Card>
  );
}

import { OversDisplay } from "../cricket/OversDisplay";
import { ScoreTypography } from "../cricket/ScoreTypography";
import { StatPill } from "../cricket/StatPill";
import { TeamAvatar } from "../cricket/TeamAvatar";
import { Badge } from "../ui/Badge";
import { Card } from "../ui/Card";
import type { InningsDetail } from "../../types/match";

export interface LiveScoreboardProps {
  innings: InningsDetail;
  oversPerInnings: number;
  isLiveView: boolean;
}

export function LiveScoreboard({ innings, oversPerInnings, isLiveView }: LiveScoreboardProps) {
  const isChase = innings.target !== null;
  const totalBalls = oversPerInnings * 6;
  const runsNeeded = isChase ? Math.max(0, (innings.target ?? 0) - innings.totalRuns) : null;
  const ballsLeft = isChase ? Math.max(0, totalBalls - innings.legalDeliveries) : null;
  const requiredRate =
    isChase && ballsLeft !== null && runsNeeded !== null && ballsLeft > 0 && runsNeeded > 0
      ? ((runsNeeded * 6) / ballsLeft).toFixed(2)
      : isChase
        ? "0.00"
        : null;

  const isAllOut = innings.wickets >= 10;

  return (
    <Card
      variant="elevated"
      aria-label={`${innings.battingTeam.name} scoreboard`}
      className="flex flex-col gap-5 p-5 sm:p-6 lg:p-7"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <TeamAvatar
            code={innings.battingTeam.shortCode}
            tone={innings.inningsNo === 1 ? "emerald" : "blue"}
            size="lg"
          />
          <div className="min-w-0">
            <p className="text-[var(--kb-text-xs)] font-semibold uppercase tracking-wider text-[var(--kb-text-muted)]">
              Innings {innings.inningsNo} · Batting
            </p>
            <h2 className="text-[var(--kb-text-h2)] font-bold text-[var(--kb-text-primary)] truncate">
              {innings.battingTeam.name}
            </h2>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {isAllOut && <Badge variant="error">All Out</Badge>}
          <Badge variant={isLiveView && innings.status === "in_progress" ? "live" : "completed"}>
            {innings.status === "in_progress" ? "In Progress" : "Completed"}
          </Badge>
        </div>
      </div>

      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="flex flex-wrap items-baseline gap-4">
          <ScoreTypography runs={innings.totalRuns} wickets={innings.wickets} size="lg" />
          <OversDisplay overs={innings.overs} className="text-base" />
          <span className="text-[var(--kb-text-xs)] text-[var(--kb-text-muted)]">
            of {oversPerInnings} ov
          </span>
        </div>

        <div className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap sm:gap-2.5">
          <StatPill label="CRR" value={innings.runRate.toFixed(2)} />
          {isChase && <StatPill label="Target" value={innings.target ?? "--"} />}
          {isChase && requiredRate !== null && <StatPill label="RRR" value={requiredRate} />}
          {isChase && ballsLeft !== null && <StatPill label="Balls Left" value={ballsLeft} />}
        </div>
      </div>

      {isChase && innings.status === "in_progress" && runsNeeded !== null && ballsLeft !== null && (
        <p className="rounded-[var(--kb-radius-sm)] border border-[var(--kb-border)] bg-[var(--kb-bg-secondary)] px-3.5 py-2 text-[var(--kb-text-sm)] text-[var(--kb-text-secondary)]">
          {runsNeeded === 0 ? (
            <span className="font-semibold text-[var(--kb-accent-primary)]">
              Target reached!
            </span>
          ) : (
            <>
              <span className="font-semibold text-[var(--kb-text-primary)]">
                {innings.battingTeam.name}
              </span>{" "}
              need{" "}
              <span className="kb-tabular font-[var(--kb-font-mono)] font-semibold text-[var(--kb-accent-primary)]">
                {runsNeeded}
              </span>{" "}
              {runsNeeded === 1 ? "run" : "runs"} from{" "}
              <span className="kb-tabular font-[var(--kb-font-mono)] font-semibold text-[var(--kb-text-primary)]">
                {ballsLeft}
              </span>{" "}
              {ballsLeft === 1 ? "ball" : "balls"}.
            </>
          )}
        </p>
      )}
    </Card>
  );
}
